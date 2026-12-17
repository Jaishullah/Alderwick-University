package edu.alderwick.alderwick_university

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONObject

class MainActivity : FlutterActivity() {
    private var saveBytes: ByteArray? = null
    private var documentResult: MethodChannel.Result? = null

    @Deprecated("Android activity result bridge")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: android.content.Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != 7401 && requestCode != 7402) return
        val pending = documentResult ?: return
        documentResult = null
        val uri = data?.data
        val bytesToSave = saveBytes
        saveBytes = null
        if (resultCode != android.app.Activity.RESULT_OK || uri == null) {
            pending.success(null)
            return
        }
        try {
            if (requestCode == 7402) {
                contentResolver.openOutputStream(uri)!!.use { it.write(bytesToSave!!) }
                pending.success(null)
                return
            }
            val column = android.provider.OpenableColumns.DISPLAY_NAME
            val name = contentResolver.query(uri, arrayOf(column), null, null, null)?.use {
                if (it.moveToFirst()) it.getString(0) else null
            } ?: "statement.txt"
            val bytes = java.io.ByteArrayOutputStream()
            contentResolver.openInputStream(uri)!!.use { stream ->
                val buffer = ByteArray(4096)
                while (true) {
                    val count = stream.read(buffer)
                    if (count < 0) break
                    require(bytes.size() + count <= 1048576)
                    bytes.write(buffer, 0, count)
                }
            }
            pending.success(mapOf("name" to name, "bytes" to bytes.toByteArray()))
        } catch (e: Exception) {
            pending.error("READ_FILE", "Choose a readable document under 1 MiB.", null)
        }
    }

    private val alias = "alderwick_session"
    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        val gen = KeyGenerator.getInstance("AES", "AndroidKeyStore")
        gen.init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        return gen.generateKey()
    }
    override fun configureFlutterEngine(engine: FlutterEngine) {
        super.configureFlutterEngine(engine)
        MethodChannel(engine.dartExecutor.binaryMessenger,"edu.alderwick/documents").setMethodCallHandler { call, result ->
            if (call.method != "choose" && call.method != "save") { result.notImplemented(); return@setMethodCallHandler }
            if (documentResult != null) { result.error("BUSY","A file is already being selected.",null); return@setMethodCallHandler }
            documentResult = result
            try {
                if (call.method == "save") {
                    saveBytes = call.argument<ByteArray>("bytes")
                    startActivityForResult(android.content.Intent(android.content.Intent.ACTION_CREATE_DOCUMENT).apply {
                        addCategory(android.content.Intent.CATEGORY_OPENABLE)
                        type = call.argument<String>("mime") ?: "application/octet-stream"
                        putExtra(android.content.Intent.EXTRA_TITLE,call.argument<String>("name"))
                    },7402)
                    return@setMethodCallHandler
                }
                startActivityForResult(android.content.Intent(android.content.Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(android.content.Intent.CATEGORY_OPENABLE)
                    type = "*/*"
                    putExtra(android.content.Intent.EXTRA_MIME_TYPES,arrayOf("text/plain","application/pdf","image/jpeg","image/png"))
                }, 7401)
            } catch (e: Exception) {
                documentResult = null
                result.error("PICKER","Document picker unavailable.",null)
            }
        }
        val prefs = getSharedPreferences("sessions", MODE_PRIVATE)
        MethodChannel(engine.dartExecutor.binaryMessenger,"edu.alderwick/session").setMethodCallHandler { call, result ->
            try {
                val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                when(call.method) {
                    "read" -> {
                        val origin = call.arguments as String
                        val saved = prefs.getString(origin,null)
                        val cookies = mutableMapOf<String,String>()
                        if(saved != null) {
                            val bytes = Base64.decode(saved,Base64.NO_WRAP)
                            cipher.init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,bytes.copyOfRange(0,12)))
                            cipher.updateAAD(origin.toByteArray())
                            val json = JSONObject(String(cipher.doFinal(bytes.copyOfRange(12,bytes.size)),Charsets.UTF_8))
                            for(name in json.keys()) cookies[name]=json.getString(name)
                        }
                        result.success(cookies)
                    }
                    "write" -> {
                        val origin = call.argument<String>("origin")!!
                        val cookies = call.argument<Map<String,String>>("cookies")!!
                        cipher.init(Cipher.ENCRYPT_MODE,key())
                        cipher.updateAAD(origin.toByteArray())
                        val bytes=cipher.iv+cipher.doFinal(JSONObject(cookies).toString().toByteArray())
                        check(prefs.edit().putString(origin,Base64.encodeToString(bytes,Base64.NO_WRAP)).commit())
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            } catch(e: Exception) { result.error("SESSION_STORAGE","Session storage unavailable",null) }
        }
    }
}
