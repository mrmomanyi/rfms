// Map of every registered tree. Each tree is drawn as its own point at its recorded
// position, and the trees of one plot are enclosed by an outline polygon.
(function () {
    'use strict';

    var el = document.getElementById('forest-map');
    if (!el || typeof L === 'undefined') return;

    var apiUrl = el.dataset.apiUrl;
    var detailTemplate = el.dataset.detailTemplate;      // e.g. /trees/__ID__/
    var POINTS_ALWAYS_MAX = 3000;    // with more trees than this, single trees appear only when zoomed in
    var POINTS_MIN_ZOOM = 15;
    var PAD_M = 3;                   // the outline sits this far outside the outer trees
    var M_PER_DEG = 111320;

    var map = L.map('forest-map').setView([0.2, 37.9], 6);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '\u00a9 OpenStreetMap contributors', maxZoom: 19
    }).addTo(map);

    var renderer = L.canvas({ padding: 0.5 });           // fast drawing for thousands of points
    var plotLayer = L.layerGroup().addTo(map);
    var treeLayer = L.layerGroup().addTo(map);           // added second, so trees draw on top of outlines
    var markers = [];
    var gated = false;                                   // true when there are too many trees to show at low zoom
    var wantTrees = true;
    var wantPlots = true;

    function $(id) { return document.getElementById(id); }

    // ---------- geometry ----------
    function cross(o, a, b) { return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]); }

    // Convex hull (Andrew's monotone chain). Points are [lng, lat].
    function convexHull(points) {
        var sorted = points.slice().sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; });
        var unique = [];
        sorted.forEach(function (p) {
            var last = unique[unique.length - 1];
            if (!last || last[0] !== p[0] || last[1] !== p[1]) unique.push(p);
        });
        if (unique.length < 3) return unique;
        var lower = [];
        unique.forEach(function (p) {
            while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], p) <= 0) lower.pop();
            lower.push(p);
        });
        var upper = [];
        for (var i = unique.length - 1; i >= 0; i--) {
            var p = unique[i];
            while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], p) <= 0) upper.pop();
            upper.push(p);
        }
        upper.pop();
        lower.pop();
        return lower.concat(upper);
    }

    // Move every corner of the outline a few metres away from the centre.
    function padHull(hull, padM) {
        var cx = 0, cy = 0;
        hull.forEach(function (p) { cx += p[0]; cy += p[1]; });
        cx /= hull.length;
        cy /= hull.length;
        var cosLat = Math.cos(cy * Math.PI / 180);
        return hull.map(function (p) {
            var dx = (p[0] - cx) * cosLat * M_PER_DEG;
            var dy = (p[1] - cy) * M_PER_DEG;
            var length = Math.sqrt(dx * dx + dy * dy) || 1;
            return [p[0] + (dx / length * padM) / (M_PER_DEG * cosLat), p[1] + (dy / length * padM) / M_PER_DEG];
        });
    }

    function merge(a, b) {
        var out = {};
        Object.keys(a).forEach(function (k) { out[k] = a[k]; });
        Object.keys(b).forEach(function (k) { out[k] = b[k]; });
        return out;
    }

    // ---------- drawing ----------
    var PLOT_STYLE = { renderer: renderer, color: '#0f766e', weight: 2, dashArray: '6 4',
                       fillColor: '#14b8a6', fillOpacity: 0.1 };

    function drawPlot(group) {
        var hull = convexHull(group.points);
        var shape;
        if (hull.length >= 3) {
            shape = L.polygon(padHull(hull, PAD_M).map(function (p) { return [p[1], p[0]]; }), PLOT_STYLE);
        } else {
            // one tree, two trees, or a perfectly straight row: draw a round outline around them
            var lng = 0, lat = 0, far = 0;
            group.points.forEach(function (p) { lng += p[0]; lat += p[1]; });
            lng /= group.points.length;
            lat /= group.points.length;
            var cosLat = Math.cos(lat * Math.PI / 180);
            group.points.forEach(function (p) {
                var dx = (p[0] - lng) * cosLat * M_PER_DEG, dy = (p[1] - lat) * M_PER_DEG;
                far = Math.max(far, Math.sqrt(dx * dx + dy * dy));
            });
            shape = L.circle([lat, lng], merge(PLOT_STYLE, { radius: far + PAD_M }));
        }
        var trees = group.points.length;
        shape.bindTooltip(group.name + ': ' + trees + ' tree' + (trees === 1 ? '' : 's') +
                          (group.county ? ' (' + group.county + ')' : ''), { sticky: true });
        plotLayer.addLayer(shape);
    }

    function colourFor(p) {
        if (p.status === 'dead') return '#d97706';
        return p.verification === 'verified' ? '#15803d' : '#4ade80';
    }

    function radiusFor(zoom) { return zoom >= 18 ? 6 : zoom >= 17 ? 5 : zoom >= 15 ? 4 : 3; }

    function popup(p) {
        var box = document.createElement('div');
        var title = document.createElement('strong');
        title.textContent = p.tree_id;
        box.appendChild(title);
        [p.species, (p.plot || 'Plot') + ', ' + p.county + ' County', p.status + ', ' + p.verification]
            .forEach(function (text) {
                var line = document.createElement('div');
                line.textContent = text;
                box.appendChild(line);
            });
        var link = document.createElement('a');
        link.href = detailTemplate.replace('__ID__', encodeURIComponent(p.tree_id));
        link.textContent = 'View details';
        box.appendChild(link);
        return box;
    }

    function addTree(feature) {
        var p = feature.properties;
        var marker = L.circleMarker([feature.geometry.coordinates[1], feature.geometry.coordinates[0]], {
            renderer: renderer, radius: radiusFor(map.getZoom()), weight: 1, color: '#ffffff',
            fillColor: colourFor(p), fillOpacity: 1
        });
        marker.bindPopup(function () { return popup(p); });
        treeLayer.addLayer(marker);
        markers.push(marker);
    }

    // ---------- what is visible ----------
    function updateView() {
        var zoom = map.getZoom();
        markers.forEach(function (m) { m.setRadius(radiusFor(zoom)); });
        var showTrees = wantTrees && !(gated && zoom < POINTS_MIN_ZOOM);
        if (showTrees) map.addLayer(treeLayer); else map.removeLayer(treeLayer);
        if (wantPlots) map.addLayer(plotLayer); else map.removeLayer(plotLayer);
        var note = $('map-note');
        if (note) {
            note.textContent = (wantTrees && gated && zoom < POINTS_MIN_ZOOM)
                ? 'Zoom in to see each tree. Plot outlines are shown until then.' : '';
        }
    }

    function bindToggles() {
        var trees = $('toggle-trees');
        var plots = $('toggle-plots');
        if (trees) trees.addEventListener('change', function () { wantTrees = this.checked; updateView(); });
        if (plots) plots.addEventListener('change', function () { wantPlots = this.checked; updateView(); });
    }

    // ---------- load ----------
    function setCount(text) {
        var count = $('map-count');
        if (count) count.textContent = text;
    }

    fetch(apiUrl, { credentials: 'same-origin' })
        .then(function (response) {
            if (!response.ok) throw new Error('Request failed');
            return response.json();
        })
        .then(function (geojson) {
            var groups = {};
            var bounds = [];
            geojson.features.forEach(function (f) {
                var p = f.properties;
                var key = p.plot_key || p.tree_id;
                var group = groups[key] || (groups[key] = {
                    name: p.plot || 'Plot', county: p.county, points: [] });
                group.points.push(f.geometry.coordinates);
                addTree(f);
                bounds.push([f.geometry.coordinates[1], f.geometry.coordinates[0]]);
            });

            var plots = Object.keys(groups);
            plots.forEach(function (key) { drawPlot(groups[key]); });
            gated = geojson.features.length > POINTS_ALWAYS_MAX;

            if (bounds.length) map.fitBounds(bounds, { padding: [30, 30], maxZoom: 18 });
            map.on('zoomend', updateView);
            bindToggles();
            updateView();
            setCount(geojson.features.length.toLocaleString() + ' trees in ' +
                     plots.length.toLocaleString() + ' plot' + (plots.length === 1 ? '' : 's'));
        })
        .catch(function () { setCount('could not be loaded'); });
})();