package ai.calltrace.mobile

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.IBinder
import android.os.Looper
import androidx.core.app.NotificationCompat
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

class LocationShareService : Service(), LocationListener {
    private val worker = Executors.newSingleThreadExecutor()
    private lateinit var locationManager: LocationManager
    private var server = ""
    private var token = ""

    override fun onCreate() {
        super.onCreate()
        locationManager = getSystemService(Context.LOCATION_SERVICE) as LocationManager
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        server = intent?.getStringExtra("server") ?: ""
        token = intent?.getStringExtra("device_token") ?: ""
        if (server.isBlank() || token.isBlank()) { stopSelf(); return START_NOT_STICKY }
        if (Build.VERSION.SDK_INT >= 26) {
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(NotificationChannel("calltrace_location", "CALLTRACE location sharing", NotificationManager.IMPORTANCE_LOW))
        }
        val notification = NotificationCompat.Builder(this, "calltrace_location")
            .setContentTitle("CALLTRACE location sharing is active")
            .setContentText("Your device location is being shared. Stop it in the app at any time.")
            .setSmallIcon(android.R.drawable.ic_menu_mylocation).setOngoing(true).build()
        startForeground(5102, notification)
        if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED &&
            checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED) {
            stopSelf(); return START_NOT_STICKY
        }
        try {
            if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED)
                locationManager.requestLocationUpdates(LocationManager.GPS_PROVIDER, 15000L, 10f, this, Looper.getMainLooper())
            locationManager.requestLocationUpdates(LocationManager.NETWORK_PROVIDER, 15000L, 25f, this, Looper.getMainLooper())
            locationManager.getLastKnownLocation(LocationManager.GPS_PROVIDER)?.let { onLocationChanged(it) }
        } catch (_: SecurityException) { stopSelf() }
        return START_NOT_STICKY
    }

    override fun onLocationChanged(location: Location) {
        val payload = JSONObject().put("latitude", location.latitude).put("longitude", location.longitude)
            .put("accuracy_m", location.accuracy.toDouble()).put("captured_at", java.time.Instant.ofEpochMilli(location.time).toString())
        worker.execute {
            try {
                val connection = URL(server.trimEnd('/') + "/api/cabin/device/location").openConnection() as HttpURLConnection
                connection.requestMethod = "POST"
                connection.connectTimeout = 15000
                connection.readTimeout = 15000
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.setRequestProperty("Authorization", "Device $token")
                connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
                val code = connection.responseCode
                val stream = if (code in 200..299) connection.inputStream else connection.errorStream
                stream?.close()
                connection.disconnect()
            } catch (_: Exception) { }
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        try { locationManager.removeUpdates(this) } catch (_: Exception) { }
        worker.shutdown()
        super.onDestroy()
    }
}
