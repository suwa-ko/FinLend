package cn.finlend.demo;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;

public final class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net";
    private static final int FILE_REQUEST = 10;
    private WebView web;
    private AppUpdates updates;
    private FrameLayout content;
    private LinearLayout startup;
    private LinearLayout recovery;
    private TextView startupStatus;
    private String assetBase;
    private String updateOrigin;
    private ValueCallback<Uri[]> fileResult;
    private boolean paused;
    private final Runnable startupTimeout =
            () -> showStartupFailure("页面加载较慢，可以重试或打开网页版。");

    @Override protected void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        assetBase = releaseString("app_asset_base");
        updateOrigin = releaseString("update_origin");
        updates = new AppUpdates(this, updateOrigin);

        content = new FrameLayout(this);
        startup = new LinearLayout(this);
        startup.setOrientation(LinearLayout.VERTICAL);
        startup.setGravity(Gravity.CENTER);
        float density = getResources().getDisplayMetrics().density;
        int padding = Math.round(24 * density);
        startup.setPadding(padding, padding, padding, padding);
        startup.setBackgroundColor(0xfff3f7f8);
        ImageView brandIcon = new ImageView(this);
        brandIcon.setImageResource(getApplicationInfo().icon);
        int iconSize = Math.round(64 * density);
        LinearLayout.LayoutParams iconLayout = new LinearLayout.LayoutParams(iconSize, iconSize);
        iconLayout.bottomMargin = Math.round(16 * density);
        startup.addView(brandIcon, iconLayout);
        startupStatus = new TextView(this);
        startupStatus.setTextSize(18);
        startupStatus.setGravity(Gravity.CENTER);
        startupStatus.setTextColor(0xff172b3a);
        startup.addView(startupStatus);
        recovery = new LinearLayout(this);
        recovery.setOrientation(LinearLayout.VERTICAL);
        startup.addView(recovery);
        addRecoveryAction("重新加载", this::startWebView);
        addRecoveryAction("用浏览器打开", this::openWebLogin);
        addRecoveryAction("检查更新", updates::check);
        content.addView(startup, new FrameLayout.LayoutParams(-1, -1));
        setContentView(content);
        startWebView();
    }

    private String releaseString(String name) {
        return getString(getResources().getIdentifier(name, "string", getPackageName()));
    }

    private void addRecoveryAction(String label, Runnable action) {
        Button button = new Button(this);
        button.setText(label);
        button.setOnClickListener(view -> action.run());
        recovery.addView(button);
    }

    private void openWebLogin() {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(updateOrigin + "/login")));
        } catch (ActivityNotFoundException missingBrowser) {
            showStartupFailure("请先在手机上启用浏览器，再打开网页版。");
        }
    }

    private void showStartupFailure(String message) {
        if (startup.getVisibility() == View.VISIBLE) {
            startupStatus.setText(message);
            recovery.setVisibility(View.VISIBLE);
        }
    }

    private void startWebView() {
        startup.removeCallbacks(startupTimeout);
        startup.setVisibility(View.VISIBLE);
        startupStatus.setText("正在加载 FinLend…");
        recovery.setVisibility(View.GONE);
        destroyWebView();
        String page;
        try (InputStream file = getAssets().open("index.html");
             ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192];
            for (int count; (count = file.read(buffer)) != -1;) bytes.write(buffer, 0, count);
            page = new String(bytes.toByteArray(), StandardCharsets.UTF_8);
        } catch (IOException unavailable) {
            Log.w("FinLend", "Could not read packaged page", unavailable);
            showStartupFailure("无法读取 APK 内置页面，请重新下载并覆盖安装。");
            return;
        }
        try {
            web = new WebView(this);
        } catch (RuntimeException unavailable) {
            Log.w("FinLend", "Failed to create system WebView", unavailable);
            showStartupFailure("系统 WebView 无法启动，请更新或启用系统 WebView。");
            return;
        }
        content.addView(web, 0, new FrameLayout.LayoutParams(-1, -1));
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
        web.addJavascriptInterface(new StartupBridge(web), "FinLendStartup");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !isLocal(request.getUrl()) || (request.isForMainFrame()
                        && !request.getUrl().getPath().equals(assetBase + "index.html"));
            }

            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                if (!HOST.equals(request.getUrl().getHost())) return null;
                return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found",
                        Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
            }

            @Override public void onPageFinished(WebView view, String url) {
                notifyVisibility();
            }

            @Override public void onReceivedError(WebView view, WebResourceRequest request,
                                                   WebResourceError error) {
                showPageError(view, request, "内置页面载入失败（WebView " + error.getErrorCode() + "）。");
            }

            @Override public void onReceivedHttpError(WebView view, WebResourceRequest request,
                                                       WebResourceResponse response) {
                showPageError(view, request, "内置页面载入失败（HTTP " + response.getStatusCode() + "）。");
            }

            @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                if (view == web) {
                    destroyWebView();
                    startup.removeCallbacks(startupTimeout);
                    startup.setVisibility(View.VISIBLE);
                    showStartupFailure("系统 WebView 已停止，请重新加载页面。");
                }
                return true;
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
        startup.postDelayed(startupTimeout, 8000);
        String entry = "https://" + HOST + assetBase + "index.html";
        web.loadDataWithBaseURL(entry, page, "text/html", null, entry);
    }

    private void showPageError(WebView view, WebResourceRequest request, String message) {
        if (view == web && request.isForMainFrame()) {
            startup.removeCallbacks(startupTimeout);
            showStartupFailure(message);
        }
    }

    public final class StartupBridge {
        private final WebView owner;

        StartupBridge(WebView owner) {
            this.owner = owner;
        }

        @JavascriptInterface public void ready() {
            runOnUiThread(() -> {
                if (web == owner) {
                    startup.removeCallbacks(startupTimeout);
                    startup.setVisibility(View.GONE);
                }
            });
        }

        @JavascriptInterface public void failed() {
            runOnUiThread(() -> {
                if (web == owner) {
                    startup.removeCallbacks(startupTimeout);
                    showStartupFailure("应用页面启动失败，请重试或打开网页版。");
                }
            });
        }
    }

    private boolean isLocal(Uri uri) {
        return "https".equals(uri.getScheme()) && HOST.equals(uri.getHost())
                && (uri.getPort() == -1 || uri.getPort() == 443)
                && uri.getPath() != null && uri.getPath().startsWith(assetBase);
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
        if (web != null) web.onPause();
        super.onPause();
    }

    @Override protected void onResume() {
        super.onResume();
        paused = false;
        if (web != null) web.onResume();
        notifyVisibility();
    }

    @Override public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override protected void onDestroy() {
        if (fileResult != null) fileResult.onReceiveValue(null);
        startup.removeCallbacks(startupTimeout);
        destroyWebView();
        updates.close();
        super.onDestroy();
    }

    private void destroyWebView() {
        if (web == null) return;
        content.removeView(web);
        web.removeJavascriptInterface("FinLendVault");
        web.removeJavascriptInterface("FinLendUpdater");
        web.removeJavascriptInterface("FinLendStartup");
        web.destroy();
        web = null;
    }
}
