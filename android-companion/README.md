# CALLTRACE Mobile Android companion (prototype)

## Implemented workflows
- Pair this Android device with a one-time code from the signed-in Mobile Cabin account.
- Call-event import is opt-in: the user taps Enable and Android prompts for call-log and contacts permissions. Metadata only; no call audio is recorded.
- Start/Stop my live location sharing: Android requests location permission, then a foreground location service sends periodic GPS/network fixes with a persistent notification.
- Second participant sharing: the account owner creates a single-use invitation in Mobile Cabin. The second participant signs into their own CALLTRACE account, generates a pairing code for their own phone, pairs it, enters the owner's invitation in this app, then explicitly taps Start location sharing. Their location is routed to the inviting account. They can stop the service at any time.

## Build
Open this folder in Android Studio (Hedgehog or newer), allow Gradle sync, then run on an Android phone. Min SDK 26, compile SDK 35. This source has not yet been built or device-tested in this workspace.

## Pair and enable
1. On the account that owns this phone, open Mobile Cabin and generate a new pairing code.
2. Enter the server URL and six-digit code in this app, then tap Pair.
3. For call metadata, tap Enable call event import and grant Android's call-log/contacts permissions if available. Tap Stop call event import to stop.
4. For your own location, tap Start my live location sharing and grant location permission. A persistent notification indicates sharing is active. Tap Stop to end it.

## Invite a second participant
1. The receiving account owner creates an invitation under Consent-based Location in Mobile Cabin.
2. The participant signs into their own CALLTRACE account and generates a device pairing code for their phone.
3. The participant pairs their phone in this app, enters the invitation code, and accepts it.
4. Only after the participant taps Start my live location sharing does their phone send location updates to the inviting account. The participant can stop at any time.

## Android and distribution restrictions
Call-log permissions are sensitive/restricted and their availability depends on Android version, OEM and app-distribution policy. Google Play distribution requires an eligible declared use case; sideloading does not guarantee access. This prototype is not a default dialer. Call events are imported only after the device owner grants permission and activates the observer; the observer currently runs while the app process is active and is not guaranteed to survive process termination. Contact names are resolved locally and only the matching name for each call event is uploaded.

Foreground location sharing is visible and user-started, with a persistent notification. Android may stop it under system restrictions; background-location behavior must be tested on the target phone. A second participant's location is never derived from a phone number.

## Production hardening still required
- Build/sign APK and test on the exact Android version and OEM.
- Add rate limits, owner approval and short expiry/revocation for pairing and share invitations.
- Configure a persistent PostgreSQL database and stable SECRET_KEY on Render.
- Add data retention/deletion controls and audit events.
