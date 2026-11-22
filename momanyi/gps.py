"""
Rules for capturing a tree's location with the device GPS.

The reading checks are plain Python. The signed token needs Django, so it is imported when used.
A web page can never prove a position is real, but these rules stop typed or edited coordinates,
poor readings and old readings, and they record the accuracy so reviewers can see it.
"""
import math

from .spatial import in_kenya

TOKEN_SALT = 'rfms.gps-capture'


def check_gps_reading(lat, lng, accuracy_m, age_s, max_accuracy_m, max_age_s):
    """Return (ok, message). The message is safe to show to the person."""
    if any(v is None or not math.isfinite(v) for v in (lat, lng, accuracy_m, age_s)):
        return False, 'The GPS reading is incomplete. Please capture your location again.'
    if not in_kenya(lat, lng):
        return False, 'These coordinates are outside Kenya.'
    if accuracy_m <= 0:
        return False, 'The GPS reading is not valid. Please capture your location again.'
    if accuracy_m > max_accuracy_m:
        return False, (f'The GPS accuracy is {accuracy_m:.0f} m, but {max_accuracy_m:g} m or better is needed. '
                       'Go outside with a clear view of the sky, hold the device still, and try again.')
    if age_s < -5 or age_s > max_age_s:
        return False, 'The GPS reading is too old. Please capture your location again.'
    return True, ''


def make_token(user_id, lat, lng, accuracy_m):
    """A signed proof that this user captured exactly this location. It cannot be edited."""
    from django.core import signing
    return signing.dumps(
        {'u': user_id, 'lat': f'{lat:.6f}', 'lng': f'{lng:.6f}', 'acc': round(accuracy_m, 1)},
        salt=TOKEN_SALT)


def read_token(token, user_id, max_age_s):
    """The token's contents, or None if it is missing, altered, expired, or belongs to someone else."""
    from django.core import signing
    if not token:
        return None
    try:
        data = signing.loads(token, salt=TOKEN_SALT, max_age=max_age_s)
    except signing.BadSignature:          # an expired token is also a BadSignature
        return None
    return data if isinstance(data, dict) and data.get('u') == user_id else None