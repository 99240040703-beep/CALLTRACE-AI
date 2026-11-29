# CALLTRACE Mobile Android companion (prototype)

This is the native Android companion scaffold for the Mobile Cabin workflow.

## What it does
- Pairs to the existing CALLTRACE API using a one-time six-digit code.
- After the user taps **Enable call event import**, asks Android for `READ_CALL_LOG` and `READ_CONTACTS`.
- Watches the Android call-log provider and uploads call metadata (number, contact display name when available, direction, status, duration and timestamp) to the paired account.
- Includes an in-app Stop button. It does not record call audio, read messages, or collect call participants' GPS.

## Build
Open the `android-companion` folder in Android Studio (Hedgehog or newer), allow Gradle sync, then run on your own Android phone. Min SDK 26. This is an early prototype; test on your exact phone/Android version before relying on it.

## Pairing
1. In Mobile Cabin, generate a NEW one-time code for the Android companion.
2. Enter the server URL and code in this app and tap Pair.
3. Tap Enable call event import and grant the Android permissions.
4. Use Stop call event import to stop uploads.

## Android restrictions
Call-log permissions are sensitive/restricted and availability depends on Android version, OEM and app distribution policy. Google Play distribution may require the app to qualify for an allowed use case; sideloading does not guarantee the OS will grant every permission. This prototype is not a default dialer and should be used only on a device you own or administer with informed consent. Contact names are resolved locally and sent only as the label attached to that call event.

## Location
The existing Mobile Cabin browser flow supports visible, permission-prompted location sharing while the page remains open. A native background location implementation is a separate next stage and must use a foreground service with a persistent notification and explicit location permission. A second participant must pair their own device and enable sharing themselves.
