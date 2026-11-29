package ai.calltrace.mobile

import android.Manifest
import android.app.Activity
import android.content.ContentResolver
import android.content.pm.PackageManager
import android.content.Intent
import android.database.ContentObserver
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.CallLog
import android.provider.ContactsContract
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private val worker = Executors.newSingleThreadExecutor()
    private val prefs by lazy { getSharedPreferences("calltrace", MODE_PRIVATE) }
    private lateinit var server: EditText
    private lateinit var code: EditText
    private lateinit var status: TextView
    private lateinit var shareCode: EditText
    private var observer: ContentObserver? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(32, 40, 32, 24) }
        root.addView(TextView(this).apply { text = "CALLTRACE MOBILE"; textSize = 24f })
        root.addView(TextView(this).apply { text = "Pair this phone, then explicitly enable call-event import. This app does not record audio or track other people." })
        server = EditText(this).apply { hint = "Server URL"; setText(prefs.getString("server", "https://calltrace-ai.onrender.com")) }
        code = EditText(this).apply { hint = "One-time pairing code"; inputType = 2 }
        status = TextView(this).apply { text = if (prefs.contains("device_token")) "Device paired. Call monitoring is OFF." else "Not paired." }
        root.addView(server); root.addView(code)
        shareCode = EditText(this).apply { hint = "Optional second-person share invitation code" }
        root.addView(shareCode)
        root.addView(Button(this).apply { text = "Accept location sharing invitation"; setOnClickListener { acceptShareInvite() } })
        root.addView(Button(this).apply { text = "Pair with CALLTRACE"; setOnClickListener { pair() } })
        root.addView(Button(this).apply { text = "Enable call event import"; setOnClickListener { requestCallPermissions() } })
        root.addView(Button(this).apply { text = "Stop call event import"; setOnClickListener { stopObserver(); status.text = "Call event import stopped." } })
        root.addView(Button(this).apply { text = "Start my live location sharing"; setOnClickListener { startMyLocation() } })
        root.addView(Button(this).apply { text = "Stop my live location sharing"; setOnClickListener { stopService(Intent(this@MainActivity, LocationShareService::class.java)); status.text = "Location sharing stopped." } })
        root.addView(status)
        setContentView(root)
    }

    private fun startMyLocation() {
        if (!prefs.contains("device_token")) { status.text = "Pair this phone first."; return }
        val needed = arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
            .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (needed.isNotEmpty()) { requestPermissions(needed.toTypedArray(), 42); return }
        beginLocationService()
    }
    private fun beginLocationService() {
        val intent = Intent(this, LocationShareService::class.java)
        intent.putExtra("server", prefs.getString("server", ""))
        intent.putExtra("device_token", prefs.getString("device_token", ""))
        try { startForegroundService(intent); status.text = "Your location sharing is ON. Use Stop to end it." }
        catch (e: Exception) { status.text = "Could not start location sharing: " + e.message }
    }

    private fun acceptShareInvite() {
        val token = prefs.getString("device_token", "") ?: ""
        val invite = shareCode.text.toString().trim()
        if (token.isBlank() || invite.isBlank()) { status.text = "Pair this phone first and enter the invitation code."; return }
        worker.execute {
            try {
                val base = prefs.getString("server", "")!!
                val connection = (URL("$base/api/cabin/device/share/accept").openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"; connectTimeout = 15000; readTimeout = 15000; doOutput = true
                    setRequestProperty("Content-Type", "application/json")
                    setRequestProperty("Authorization", "Device $token")
                }
                connection.outputStream.use { it.write(JSONObject().put("code", invite).toString().toByteArray(Charsets.UTF_8)) }
                val codeResult = connection.responseCode
                val stream = if (codeResult in 200..299) connection.inputStream else connection.errorStream
                val response = stream.bufferedReader().use { it.readText() }
                connection.disconnect()
                if (codeResult !in 200..299) throw IllegalStateException(response)
                runOnUiThread { status.text = "Invitation accepted. Location is not shared until the phone owner taps Start." }
            } catch (e: Exception) { runOnUiThread { status.text = "Could not accept invitation: " + e.message } }
        }
    }

    private fun pair() {
        val base = server.text.toString().trim().trimEnd('/')
        val pairCode = code.text.toString().trim()
        if (base.isBlank() || pairCode.length != 6) { status.text = "Enter the server URL and six-digit pairing code."; return }
        prefs.edit().putString("server", base).apply()
        worker.execute {
            try {
                val response = postJson("$base/api/cabin/pair/finish", JSONObject().put("code", pairCode).put("label", android.os.Build.MODEL))
                prefs.edit().putString("device_token", response.getString("device_token")).putLong("last_call_date", 0L).apply()
                runOnUiThread { status.text = "Paired. Call monitoring remains OFF until you enable it." }
            } catch (e: Exception) { runOnUiThread { status.text = "Pairing failed: ${e.message}" } }
        }
    }

    private fun requestCallPermissions() {
        if (!prefs.contains("device_token")) { status.text = "Pair this phone first."; return }
        val needed = arrayOf(Manifest.permission.READ_CALL_LOG, Manifest.permission.READ_CONTACTS)
            .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (needed.isNotEmpty()) requestPermissions(needed.toTypedArray(), 41) else startObserver()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, results)
        if (requestCode == 41) {
            if (checkSelfPermission(Manifest.permission.READ_CALL_LOG) == PackageManager.PERMISSION_GRANTED) startObserver()
            else status.text = "Call-log permission was not granted. No call events will be imported."
        } else if (requestCode == 42) {
            if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
                checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED) beginLocationService()
            else status.text = "Location permission denied. No location will be shared."
        }
    }

    private fun startObserver() {
        if (checkSelfPermission(Manifest.permission.READ_CALL_LOG) != PackageManager.PERMISSION_GRANTED) return
        if (observer != null) return
        val obs = object : ContentObserver(Handler(Looper.getMainLooper())) {
            override fun onChange(selfChange: Boolean, uri: Uri?) { syncRecentCalls() }
        }
        observer = obs
        contentResolver.registerContentObserver(CallLog.Calls.CONTENT_URI, true, obs)
        status.text = "Call-event import is ON while this app's observer is active. You can stop it here."
        syncRecentCalls()
    }

    private fun stopObserver() {
        observer?.let { contentResolver.unregisterContentObserver(it) }
        observer = null
    }

    private fun syncRecentCalls() {
        if (checkSelfPermission(Manifest.permission.READ_CALL_LOG) != PackageManager.PERMISSION_GRANTED) return
        worker.execute {
            val last = prefs.getLong("last_call_date", 0L)
            val projection = arrayOf(CallLog.Calls.NUMBER, CallLog.Calls.TYPE, CallLog.Calls.DATE, CallLog.Calls.DURATION, CallLog.Calls.CACHED_NAME)
            val cursor = contentResolver.query(CallLog.Calls.CONTENT_URI, projection, "${CallLog.Calls.DATE} > ?", arrayOf(last.toString()), "${CallLog.Calls.DATE} ASC") ?: return@execute
            cursor.use {
                val numberCol = it.getColumnIndexOrThrow(CallLog.Calls.NUMBER)
                val typeCol = it.getColumnIndexOrThrow(CallLog.Calls.TYPE)
                val dateCol = it.getColumnIndexOrThrow(CallLog.Calls.DATE)
                val durationCol = it.getColumnIndexOrThrow(CallLog.Calls.DURATION)
                val nameCol = it.getColumnIndexOrThrow(CallLog.Calls.CACHED_NAME)
                while (it.moveToNext()) {
                    val number = it.getString(numberCol) ?: continue
                    val type = it.getInt(typeCol)
                    val direction = when (type) {
                        CallLog.Calls.INCOMING_TYPE -> "incoming"
                        CallLog.Calls.OUTGOING_TYPE -> "outgoing"
                        CallLog.Calls.MISSED_TYPE, CallLog.Calls.REJECTED_TYPE, CallLog.Calls.BLOCKED_TYPE -> "missed"
                        else -> continue
                    }
                    val date = it.getLong(dateCol)
                    val duration = it.getLong(durationCol).coerceIn(0, 86400).toInt()
                    val name = it.getString(nameCol) ?: lookupContact(number)
                    val statusValue = if (direction == "missed") "missed" else if (duration > 0) "completed" else "declined"
                    val payload = JSONObject().put("number", number).put("contact_name", name)
                        .put("direction", direction).put("status", statusValue)
                        .put("duration_seconds", duration).put("occurred_at", Instant.ofEpochMilli(date).toString())
                    try {
                        val base = prefs.getString("server", "")!!
                        postJson("$base/api/cabin/device/call-event", payload, "Device " + prefs.getString("device_token", ""))
                        prefs.edit().putLong("last_call_date", date).apply()
                    } catch (_: Exception) { status.post { status.text = "Call event upload failed. Check internet and pairing." }; return@execute }
                }
            }
        }
    }

    private fun lookupContact(number: String): String {
        if (checkSelfPermission(Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) return ""
        val uri = Uri.withAppendedPath(ContactsContract.PhoneLookup.CONTENT_FILTER_URI, Uri.encode(number))
        contentResolver.query(uri, arrayOf(ContactsContract.PhoneLookup.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) return it.getString(0) ?: ""
        }
        return ""
    }

    private fun postJson(url: String, body: JSONObject, authorization: String? = null): JSONObject {
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"; connectTimeout = 15000; readTimeout = 15000
            doOutput = true; setRequestProperty("Content-Type", "application/json")
            if (authorization != null) setRequestProperty("Authorization", authorization)
        }
        connection.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        val stream = if (connection.responseCode in 200..299) connection.inputStream else connection.errorStream
        val text = stream.bufferedReader().use { it.readText() }
        if (connection.responseCode !in 200..299) throw IllegalStateException(text)
        connection.disconnect()
        return JSONObject(text)
    }

    override fun onDestroy() { stopObserver(); worker.shutdown(); super.onDestroy() }
}
