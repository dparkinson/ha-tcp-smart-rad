"""TCP Smart Rad constants."""

DOMAIN = "tcp_smart_rad"
NAME = "TCP Smart Rad"
# Public Firebase client key for the backend used by TCP Smart Rad, retrieved from:
# https://oem1-elife-cloud-prod.firebaseapp.com/__/firebase/init.json
# Identifies the Firebase project for login/token renewal; it is not a personal
# credential or an administrator key. Account authentication and database security
# rules govern radiator access.
API_KEY = "AIzaSyAeYKsEcuMN599iT5NHGoJnEIaaXp_yHAE"
DATABASE_URL = "https://oem1-elife-cloud-prod.firebaseio.com"
POLL_SECONDS = 60
HISTORY_SECONDS = 900
DISCOVERY_SECONDS = 900
