
// Tree registration page: GPS-only location capture, species suggestions and form checks.
(function () {
    'use strict';

    // The page checks for this flag. If it is missing, this file did not load or has a typing error in it.
    window.__rfmsRegistrationLoaded = true;

    var form = document.getElementById('tree-registration-form');
    if (!form) return;

    var CHECK_URL = form.dataset.checkUrl;
    var SUBCOUNTIES_URL = form.dataset.subcountiesUrl;
    var SPECIES_URL = form.dataset.speciesUrl;
    var MAX_ACCURACY = parseFloat(form.dataset.maxAccuracy) || 30;   // metres
    var GOOD_ENOUGH = Math.min(10, MAX_ACCURACY);                    // stop early when this good
    var CAPTURE_MS = 20000;                                          // look for the best reading this long
    var DEFAULT_CENTER = [-0.0236, 37.9062];                         // Kenya
    var DEFAULT_ZOOM = 6;

    var map = null;
    var marker = null;
    var circle = null;
    var watchId = null;
    var captureTimer = null;
    var best = null;

    function $(id) { return document.getElementById(id); }
    function value(id) { var el = $(id); return el ? (el.value || '').trim() : ''; }

    // ---------- helpers ----------
    function showToast(message, type) {
        var colours = {
            success: ['#dcfce7', '#14532d', '#15803d'],
            error: ['#fee2e2', '#b91c1c', '#b91c1c'],
            warning: ['#fef3c7', '#92400e', '#d97706'],
            info: ['#dbeafe', '#1e3a8a', '#2563eb']
        };
        var c = colours[type] || colours.info;
        var div = document.createElement('div');
        div.className = 'toast';
        div.setAttribute('role', 'status');
        div.textContent = message;
        div.style.background = c[0];
        div.style.color = c[1];
        div.style.borderLeftColor = c[2];
        document.body.appendChild(div);
        setTimeout(function () { if (div.parentNode) div.parentNode.removeChild(div); }, 4000);
    }

    function getCookie(name) {
        var found = null;
        document.cookie.split(';').forEach(function (part) {
            part = part.trim();
            if (part.indexOf(name + '=') === 0) found = decodeURIComponent(part.substring(name.length + 1));
        });
        return found;
    }

    function setValidation(message, type) {
        var box = $('coordinate-validation-status');
        var icons = { success: '\u2705', error: '\u274c', warning: '\u26a0\ufe0f', loading: '\u23f3' };
        box.className = 'validation-box status-' + type;
        box.querySelector('.validation-icon').textContent = icons[type] || '\u26a0\ufe0f';
        box.querySelector('.validation-text').textContent = message;
    }

    function setCheck(id, ok, text) {
        var el = $(id);
        if (el) el.textContent = (ok ? '\u2705 ' : '\u274c ') + text;
    }

    // ---------- form checks ----------
    function checkFormValidity() {
        var locationCaptured = $('coords-validated').value === 'true' && !!value('gps-token');
        var speciesOk = value('species-name').length >= 2;
        var detailsOk = !!(value('county') && value('subcounty') && value('plot-name') &&
                           value('forest-category') && value('tree-status'));
        var contributorOk = !!(value('contributor-type') && value('contributor-name'));

        setCheck('check-coords', locationCaptured, 'Location captured with GPS');
        setCheck('check-species', speciesOk, 'Tree species entered');
        setCheck('check-location', detailsOk, 'County, sub-county and plot complete');
        setCheck('check-contributor', contributorOk, 'Contributor information complete');

        var all = locationCaptured && speciesOk && detailsOk && contributorOk;
        var submit = $('register-btn');
        if (submit) submit.disabled = !all;
        return all;
    }

    // ---------- map (view only) ----------
    function initMap() {
        if (typeof L === 'undefined') {
            $('map').textContent = 'The map could not be loaded. You can still capture your location.';
            return;
        }
        map = L.map('map').setView(DEFAULT_CENTER, DEFAULT_ZOOM);
        var street = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '\u00a9 OpenStreetMap contributors', maxZoom: 19
        });
        var satellite = L.tileLayer(
            'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
            { attribution: '\u00a9 Esri', maxZoom: 19 });
        street.addTo(map);

        $('toggle-satellite').addEventListener('change', function () {
            if (this.checked) { map.removeLayer(street); satellite.addTo(map); }
            else { map.removeLayer(satellite); street.addTo(map); }
        });
        $('zoom-in-btn').addEventListener('click', function () { map.zoomIn(); });
        $('zoom-out-btn').addEventListener('click', function () { map.zoomOut(); });
        // There is deliberately no click handler: the map cannot be used to set the location.
    }

    function showOnMap(lat, lng, accuracy) {
        if (!map) return;
        if (marker) map.removeLayer(marker);
        if (circle) map.removeLayer(circle);
        marker = L.marker([lat, lng], { draggable: false, title: 'Captured location' }).addTo(map);
        circle = L.circle([lat, lng], {
            radius: accuracy, color: '#15803d', weight: 1, fillColor: '#4ade80', fillOpacity: 0.2
        }).addTo(map);
        map.fitBounds(circle.getBounds(), { maxZoom: 19, padding: [30, 30] });
    }

    function getAddressDetails(lat, lng) {
        fetch('https://nominatim.openstreetmap.org/reverse?format=json&lat=' + lat + '&lon=' + lng +
              '&zoom=18&addressdetails=1&accept-language=en')
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data || !data.display_name) return;
                $('address-text').textContent = data.display_name;
                var a = data.address || {};
                var parts = [];
                if (a.road) parts.push('Road: ' + a.road);
                if (a.suburb) parts.push('Suburb: ' + a.suburb);
                var place = a.city || a.town || a.village;
                if (place) parts.push('Place: ' + place);
                if (a.county) parts.push('County: ' + a.county);
                $('place-details').textContent = parts.join(' | ');
            })
            .catch(function () { /* the address is only for information */ });
    }

    // ---------- GPS capture ----------
    function clearLocation() {
        $('latitude').value = '';
        $('longitude').value = '';
        $('gps-token').value = '';
        $('coords-validated').value = 'false';
        $('address-text').textContent = 'No location selected';
        $('place-details').textContent = '';
        if (marker && map) { map.removeLayer(marker); marker = null; }
        if (circle && map) { map.removeLayer(circle); circle = null; }
    }

    function stopCapture() {
        if (watchId !== null && navigator.geolocation) navigator.geolocation.clearWatch(watchId);
        watchId = null;
        clearTimeout(captureTimer);
        captureTimer = null;
        var button = $('capture-gps-btn');
        button.disabled = false;
        button.textContent = $('coords-validated').value === 'true' ? 'Capture again' : 'Capture my location';
    }

    function startCapture() {
        if (!navigator.geolocation) {
            setValidation('This device cannot provide a GPS location. Please use a phone.', 'error');
            return;
        }
        if (window.isSecureContext === false) {
            setValidation('GPS only works on secure (https) pages.', 'error');
            return;
        }
        stopCapture();
        best = null;
        clearLocation();
        checkFormValidity();

        var button = $('capture-gps-btn');
        button.disabled = true;
        button.textContent = 'Finding your position\u2026';
        $('accuracy-value').textContent = 'searching\u2026';
        setValidation('Finding your position. Stay outdoors and keep the device still.', 'loading');

        watchId = navigator.geolocation.watchPosition(onReading, onGeoError,
            { enableHighAccuracy: true, timeout: 25000, maximumAge: 0 });
        captureTimer = setTimeout(finishCapture, CAPTURE_MS);
    }

    function onReading(position) {
        var c = position.coords;
        if (!best || c.accuracy < best.accuracy) {
            best = { lat: c.latitude, lng: c.longitude, accuracy: c.accuracy, time: position.timestamp };
        }
        $('accuracy-value').textContent = 'about ' + Math.round(best.accuracy) + ' m (still improving)';
        if (best.accuracy <= GOOD_ENOUGH) finishCapture();
    }

    function onGeoError(error) {
        stopCapture();
        var text = 'The GPS could not find your position. Please try again outdoors.';
        if (error.code === error.PERMISSION_DENIED) {
            text = 'Location access was refused. Allow location for this site in your browser settings, then try again.';
        } else if (error.code === error.TIMEOUT) {
            text = 'The GPS took too long. Move outdoors, away from buildings, and try again.';
        }
        $('accuracy-value').textContent = 'not measured';
        setValidation(text, 'error');
    }

    function finishCapture() {
        var reading = best;
        stopCapture();
        if (!reading) {
            $('accuracy-value').textContent = 'not measured';
            setValidation('No GPS reading was received. Move outdoors and try again.', 'error');
            return;
        }
        if (reading.accuracy > MAX_ACCURACY) {
            $('accuracy-value').textContent = 'about ' + Math.round(reading.accuracy) + ' m (too rough)';
            setValidation('The GPS accuracy is ' + Math.round(reading.accuracy) + ' m, but ' + MAX_ACCURACY +
                          ' m or better is needed. Go outside with a clear view of the sky and try again.', 'error');
            return;
        }
        sendReading(reading);
    }

    function sendReading(reading) {
        setValidation('Checking this location\u2026', 'loading');
        var lat = reading.lat.toFixed(6);
        var lng = reading.lng.toFixed(6);
        var ageSeconds = Math.max(0, (Date.now() - reading.time) / 1000);

        fetch(CHECK_URL, {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') },
            body: JSON.stringify({ latitude: lat, longitude: lng, accuracy: reading.accuracy, age_seconds: ageSeconds })
        })
        .then(function (r) { return r.json(); })
        .then(function (data) {
            if (data.available) {
                $('latitude').value = lat;
                $('longitude').value = lng;
                $('gps-token').value = data.token || '';
                $('coords-validated').value = 'true';
                $('accuracy-value').textContent = 'within about ' + Math.round(reading.accuracy) + ' m';
                showOnMap(reading.lat, reading.lng, reading.accuracy);
                getAddressDetails(reading.lat, reading.lng);
                setValidation(data.message, data.status === 'warning' ? 'warning' : 'success');
            } else {
                $('accuracy-value').textContent = 'not accepted';
                setValidation(data.message || 'This location was not accepted.', 'error');
            }
            stopCapture();
            checkFormValidity();
        })
        .catch(function () {
            setValidation('Could not check the location. Please try again.', 'error');
        });
    }

    // ---------- species suggestions ----------
    function initSpecies() {
        var input = $('species-name');
        var box = $('species-results');
        var timer = null;

        function close() {
            box.style.display = 'none';
            input.setAttribute('aria-expanded', 'false');
        }

        function choose(label) {
            input.value = label;
            close();
            checkFormValidity();
        }

        function render(results) {
            box.textContent = '';
            if (!results.length) {
                var none = document.createElement('div');
                none.className = 'search-result';
                none.textContent = 'No similar species found. You can type a new name.';
                box.appendChild(none);
            }
            results.forEach(function (item) {
                var row = document.createElement('div');
                row.className = 'search-result';
                row.setAttribute('role', 'option');
                row.tabIndex = 0;
                row.appendChild(document.createTextNode(item.label));
                if (item.similar) {
                    var hint = document.createElement('small');
                    hint.textContent = '  similar spelling';
                    row.appendChild(hint);
                }
                row.addEventListener('click', function () { choose(item.label); });
                row.addEventListener('keydown', function (e) {
                    if (e.key === 'Enter') { e.preventDefault(); choose(item.label); }
                    if (e.key === 'ArrowDown' && row.nextSibling) row.nextSibling.focus();
                    if (e.key === 'ArrowUp') (row.previousSibling || input).focus();
                    if (e.key === 'Escape') { close(); input.focus(); }
                });
                box.appendChild(row);
            });
            box.style.display = 'block';
            input.setAttribute('aria-expanded', 'true');
        }

        input.addEventListener('input', function () {
            clearTimeout(timer);
            var text = input.value.trim();
            if (text.length < 2) { close(); return; }
            timer = setTimeout(function () {
                fetch(SPECIES_URL + '?q=' + encodeURIComponent(text))
                    .then(function (r) { return r.json(); })
                    .then(function (data) { render(data.results); })
                    .catch(function () { close(); });      // suggestions are a help, not a requirement
            }, 250);
        });

        input.addEventListener('keydown', function (e) {
            if (e.key === 'ArrowDown' && box.style.display === 'block' && box.firstChild) {
                e.preventDefault();
                box.firstChild.focus();
            }
            if (e.key === 'Escape') close();
            if (e.key === 'Enter') e.preventDefault();      // do not submit the form from this box
        });

        document.addEventListener('click', function (e) {
            if (e.target !== input && !box.contains(e.target)) close();
        });

        // "Did you mean...?" buttons shown by the server
        document.querySelectorAll('[data-fill]').forEach(function (button) {
            button.addEventListener('click', function () {
                choose(button.dataset.fill);
                var confirm = document.querySelector('input[name="confirm_new_species"]');
                if (confirm) confirm.checked = false;
            });
        });
    }

    // ---------- county -> sub-county ----------
    function loadSubcounties(selectedId) {
        var county = $('county');
        var sub = $('subcounty');
        sub.textContent = '';
        var first = document.createElement('option');
        first.value = '';
        first.textContent = 'Select Sub-County';
        sub.appendChild(first);
        sub.disabled = true;

        if (!county.value) { checkFormValidity(); return Promise.resolve(); }

        return fetch(SUBCOUNTIES_URL + '?county_id=' + encodeURIComponent(county.value))
            .then(function (r) {
                if (!r.ok) throw new Error('Request failed');
                return r.json();
            })
            .then(function (data) {
                data.subcounties.forEach(function (item) {
                    var option = document.createElement('option');
                    option.value = item.id;
                    option.textContent = item.name;
                    if (selectedId && String(item.id) === String(selectedId)) option.selected = true;
                    sub.appendChild(option);
                });
                sub.disabled = data.subcounties.length === 0;
                if (!data.subcounties.length) showToast('No sub-counties found for this county.', 'warning');
                checkFormValidity();
            })
            .catch(function () { showToast('Could not load sub-counties.', 'error'); });
    }

    // ---------- start up ----------
    // Each part starts on its own, so a problem in one cannot stop the others.
    var startupProblems = [];

    function safely(name, fn) {
        try { fn(); } catch (err) {
            console.error('Registration page: "' + name + '" did not start:', err);
            startupProblems.push(name);
        }
    }

    function showStartupProblems() {
        var box = document.createElement('div');
        box.className = 'alert alert-error';
        box.setAttribute('role', 'alert');
        box.textContent = 'Part of this page did not load correctly (' + startupProblems.join(', ') +
            '). Refresh the page with Ctrl+F5. If it keeps happening, tell the administrator.';
        form.insertBefore(box, form.firstChild);
    }

    document.addEventListener('DOMContentLoaded', function () {
        safely('map', initMap);
        safely('species suggestions', initSpecies);
        safely('location capture', function () { $('capture-gps-btn').addEventListener('click', startCapture); });
        safely('county and sub-county', function () {
            $('county').addEventListener('change', function () { loadSubcounties(null); });
        });
        safely('form checks', function () {
            ['subcounty', 'plot-name', 'species-name', 'forest-category', 'tree-status',
             'contributor-type', 'contributor-name'].forEach(function (id) {
                var el = $(id);
                if (!el) { startupProblems.push('missing field ' + id); return; }
                el.addEventListener('change', checkFormValidity);
                el.addEventListener('input', checkFormValidity);
            });
        });
        safely('submit', function () {
            form.addEventListener('submit', function (e) {
                if (!checkFormValidity()) {
                    e.preventDefault();
                    showToast('Please complete all the checks first.', 'error');
                    return;
                }
                var button = $('register-btn');
                setTimeout(function () { button.disabled = true; button.textContent = 'Registering\u2026'; }, 0);
            });
        });

        // Restore the form after the server sent it back with an error
        safely('restore', function () {
            var pending = value('county') ? loadSubcounties($('subcounty').dataset.selected) : Promise.resolve();
            pending.then(function () {
                var lat = parseFloat(value('latitude'));
                var lng = parseFloat(value('longitude'));
                if (!isNaN(lat) && !isNaN(lng) && value('gps-token')) {
                    $('coords-validated').value = 'true';
                    if (map) { marker = L.marker([lat, lng], { draggable: false }).addTo(map); map.setView([lat, lng], 18); }
                    setValidation('Your earlier GPS capture is kept. Capture again if it has expired.', 'warning');
                    $('capture-gps-btn').textContent = 'Capture again';
                }
                checkFormValidity();
            });
        });

        if (startupProblems.length) showStartupProblems();
    });
})();