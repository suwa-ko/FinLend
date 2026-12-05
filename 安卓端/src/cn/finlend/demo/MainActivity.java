package cn.finlend.demo;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.WindowInsets;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.Collections;

public final class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net";
    private static final String PREFIX = "/mobile/";
    private static final String ENTRY = "https://" + HOST + PREFIX + "index.html";
    private static final int FILE_REQUEST = 10;
    private WebView web;
    private AppUpdates updates;
    private ValueCallback<Uri[]> fileResult;
    private boolean paused;

    @Override protected void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        web = new WebView(this);
        setContentView(web);
        updates = new AppUpdates(this, getString(getResources().getIdentifier(
                "update_origin", "string", getPackageName())));
        web.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets edges = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
                view.setPadding(edges.left, edges.top, edges.right, edges.bottom);
            }
            return insets;
        });
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.addJavascriptInterface(new RefreshVault(this), "FinLendVault");
        web.addJavascriptInterface(updates, "FinLendUpdater");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !isLocal(request.getUrl()) || (request.isForMainFrame()
                        && !request.getUrl().getPath().equals(PREFIX + "index.html"));
            }

            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (!HOST.equals(uri.getHost())) return null;
                if (isLocal(uri)) {
                    String file = uri.getPath().substring(PREFIX.length());
                    if (file.matches("(index\\.html|assets/[A-Za-z0-9_.-]+)")) {
                        try {
                            String mime = file.endsWith(".html") ? "text/html"
                                    : file.endsWith(".css") ? "text/css" : "application/javascript";
                            return new WebResourceResponse(mime, "UTF-8", 200, "OK",
                                    Collections.singletonMap("Content-Security-Policy",
                                            "default-src 'self'; script-src 'self'; connect-src 'self' https:; "
                                            + "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; "
                                            + "frame-src 'none'; object-src 'none'; base-uri 'none'"),
                                    getAssets().open(file));
                        } catch (IOException ignored) {
                            // An unknown path has no packaged resource.
                        }
                    }
                }
                return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found",
                        Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
            }

            @Override public void onPageFinished(WebView view, String url) {
                notifyVisibility();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                                      FileChooserParams params) {
                if (fileResult != null) fileResult.onReceiveValue(null);
                fileResult = callback;
                Intent imagePicker = new Intent(Intent.ACTION_OPEN_DOCUMENT)
                        .addCategory(Intent.CATEGORY_OPENABLE).setType("image/*");
                try {
                    startActivityForResult(imagePicker, FILE_REQUEST);
                } catch (ActivityNotFoundException missingPicker) {
                    fileResult.onReceiveValue(null);
                    fileResult = null;
                }
                return true;
            }
        });
        web.loadUrl(ENTRY);
    }

    private static boolean isLocal(Uri uri) {
        return "https".equals(uri.getScheme()) && HOST.equals(uri.getHost())
                && (uri.getPort() == -1 || uri.getPort() == 443)
                && uri.getPath() != null && uri.getPath().startsWith(PREFIX);
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FILE_REQUEST && fileResult != null) {
            fileResult.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultCode, data));
            fileResult = null;
        }
        if (requestCode == AppUpdates.INSTALL_PERMISSION) updates.resumeInstall();
    }

    private void notifyVisibility() {
        if (web != null) web.evaluateJavascript("window.finlendPaused=" + paused
                + ";document.dispatchEvent(new Event('visibilitychange'));", null);
    }

    @Override protected void onPause() {
        paused = true;
        notifyVisibility();
        web.onPause();
        super.onPause();
    }

    @Override protected void onResume() {
        super.onResume();
        paused = false;
        web.onResume();
        notifyVisibility();
    }

    @Override public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override protected void onDestroy() {
        if (fileResult != null) fileResult.onReceiveValue(null);
        web.removeJavascriptInterface("FinLendVault");
        web.removeJavascriptInterface("FinLendUpdater");
        updates.close();
        web.destroy();
        super.onDestroy();
    }
}
