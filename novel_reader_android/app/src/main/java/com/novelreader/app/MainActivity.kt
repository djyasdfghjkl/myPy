package com.novelreader.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import kotlinx.coroutines.*
import java.io.File

/**
 * 主界面 - WebView + JavaScript 异步桥接
 * 所有网络操作在后台协程执行，不阻塞 WebView UI
 */
class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private val gson = Gson()
    private val scope = CoroutineScope(Dispatchers.Main + SupervisorJob())

    private val rootDir: File
        get() = File(Environment.getExternalStorageDirectory(), "novel_reader")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        webView = WebView(this)
        setContentView(webView)

        requestStoragePermission()
        setupWebView()
        webView.loadUrl("file:///android_asset/index.html")
    }

    override fun onDestroy() {
        super.onDestroy()
        scope.cancel()
    }

    private fun requestStoragePermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            try {
                val intent = Intent(android.provider.Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION)
                intent.data = Uri.parse("package:$packageName")
                startActivity(intent)
            } catch (e: Exception) {
                e.printStackTrace()
            }
        } else {
            ActivityCompat.requestPermissions(
                this,
                arrayOf(Manifest.permission.WRITE_EXTERNAL_STORAGE),
                100
            )
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView() {
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = true
            allowContentAccess = true
            useWideViewPort = true
            builtInZoomControls = false
        }
        webView.webChromeClient = WebChromeClient()
        webView.addJavascriptInterface(JSBridge(), "AndroidBridge")
    }

    /** 向 JS 发送异步回调结果 */
    private fun callJS(callbackId: String, json: String) {
        val escaped = json
            .replace("\\", "\\\\")
            .replace("'", "\\'")
            .replace("\n", "\\n")
            .replace("\r", "\\r")
        webView.post {
            webView.evaluateJavascript(
                "window.__asyncCallback('$callbackId', '$escaped')",
                null
            )
        }
    }

    /** JavaScript 桥接 - 全部异步返回 */
    inner class JSBridge {

        @JavascriptInterface
        fun search(keyword: String, callbackId: String) {
            scope.launch {
                try {
                    val result = ScraperEngine.search(keyword)
                    callJS(callbackId, gson.toJson(result))
                } catch (e: Exception) {
                    callJS(callbackId, """{"results":[],"total":0,"error":"${e.message}"""")
                }
            }
        }

        @JavascriptInterface
        fun getChapters(tagSlug: String, callbackId: String) {
            scope.launch {
                try {
                    val result = ScraperEngine.getChapters(tagSlug)
                    callJS(callbackId, gson.toJson(result))
                } catch (e: Exception) {
                    callJS(callbackId, """{"chapters":[],"total":0,"error":"${e.message}"""")
                }
            }
        }

        @JavascriptInterface
        fun getContent(url: String, callbackId: String) {
            scope.launch {
                try {
                    val result = ScraperEngine.getContent(url)
                    callJS(callbackId, gson.toJson(result))
                } catch (e: Exception) {
                    callJS(callbackId, """{"title":"","content":"","url":"$url","error":"${e.message}"""")
                }
            }
        }

        @JavascriptInterface
        fun saveFile(dirName: String, fileName: String, content: String) {
            scope.launch(Dispatchers.IO) {
                try {
                    val bookDir = File(rootDir, dirName)
                    if (!bookDir.exists()) bookDir.mkdirs()
                    val file = File(bookDir, fileName)
                    file.writeText(content, Charsets.UTF_8)
                } catch (e: Exception) {
                    e.printStackTrace()
                }
            }
        }

        @JavascriptInterface
        fun saveChapterFiles(dirName: String, filesJson: String) {
            scope.launch(Dispatchers.IO) {
                try {
                    val bookDir = File(rootDir, dirName)
                    if (!bookDir.exists()) bookDir.mkdirs()

                    val type = object : TypeToken<List<List<String>>>() {}.type
                    val entries: List<List<String>> = gson.fromJson(filesJson, type)
                    for (entry in entries) {
                        if (entry.size < 2) continue
                        val fileName = entry[0].replace("/", "_").replace(":", "_")
                        val file = File(bookDir, "$fileName.txt")
                        file.writeText(entry[1], Charsets.UTF_8)
                    }
                } catch (e: Exception) {
                    e.printStackTrace()
                }
            }
        }

        @JavascriptInterface
        fun getSavePath(): String {
            return rootDir.absolutePath
        }
    }
}
