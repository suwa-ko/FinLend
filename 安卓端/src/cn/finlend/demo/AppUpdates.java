package cn.finlend.demo;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.provider.Settings;
import android.webkit.JavascriptInterface;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONObject;

public final class AppUpdates {
    static final int INSTALL_PERMISSION = 11;
    private final Activity activity;
    private final String origin;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private boolean busy;
    private boolean awaitingPermission;

    AppUpdates(Activity activity, String origin) {
        this.activity = activity;
        this.origin = origin;
    }

    @JavascriptInterface public void check() {
        activity.runOnUiThread(() -> {
            if (busy || activity.isDestroyed()) return;
            busy = true;
            message("正在检查更新…");
            executor.execute(() -> {
                try {
                    JSONObject release = readRelease();
                    int version = release.getInt("versionCode");
                    String name = release.getString("versionName");
                    String hash = release.getString("sha256");
                    String file = release.getString("apk");
                    if (!name.matches("[0-9]+\\.[0-9]+\\.[0-9]+")
                            || !file.equals("FinLend-" + name + ".apk")
                            || !hash.matches("[0-9a-fA-F]{64}")) throw new IOException("Invalid release");
                    if (version <= installed().versionCode) {
                        finish("已是最新版本");
                    } else {
                        activity.runOnUiThread(() -> {
                            if (activity.isDestroyed()) return;
                            AlertDialog dialog = new AlertDialog.Builder(activity)
                                    .setTitle("发现新版本 " + name)
                                    .setMessage("下载后由 Android 系统确认覆盖安装。")
                                    .setNegativeButton("稍后", (d, w) -> busy = false)
                                    .setPositiveButton("下载更新", (d, w) -> executor.execute(() -> download(file, hash, version)))
                                    .create();
                            dialog.setOnCancelListener(d -> busy = false);
                            dialog.show();
                        });
                    }
                } catch (Exception e) {
                    finish("检查更新失败，请稍后重试");
                }
            });
        });
    }

    private HttpsURLConnection connect(String file) throws IOException {
        HttpsURLConnection connection = (HttpsURLConnection) new URL(origin + "/android/" + file).openConnection();
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(8000);
        connection.setReadTimeout(15000);
        if (connection.getResponseCode() != 200) {
            connection.disconnect();
            throw new IOException("Update server response");
        }
        return connection;
    }

    private JSONObject readRelease() throws IOException, org.json.JSONException {
        HttpsURLConnection connection = connect("latest.json");
        try (InputStream source = connection.getInputStream();
             ByteArrayOutputStream json = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[1024];
            for (int count; (count = source.read(buffer)) != -1;) {
                if (json.size() + count > 8192) throw new IOException("Release manifest too large");
                json.write(buffer, 0, count);
            }
            return new JSONObject(new String(json.toByteArray(), StandardCharsets.UTF_8));
        } finally {
            connection.disconnect();
        }
    }

    private PackageInfo installed() throws PackageManager.NameNotFoundException {
        return activity.getPackageManager().getPackageInfo(activity.getPackageName(), PackageManager.GET_SIGNATURES);
    }

    private static Set<Signature> signers(PackageInfo info) {
        return new HashSet<>(Arrays.asList(info.signatures));
    }

    private void download(String filename, String expectedHash, int version) {
        File destination = UpdateFiles.file(activity);
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            HttpsURLConnection connection = connect(filename);
            try (InputStream source = connection.getInputStream(); FileOutputStream target = new FileOutputStream(destination)) {
                byte[] buffer = new byte[16384];
                int total = 0;
                for (int count; (count = source.read(buffer)) != -1;) {
                    total += count;
                    if (total > 64 * 1024 * 1024) throw new IOException("APK too large");
                    target.write(buffer, 0, count);
                    digest.update(buffer, 0, count);
                }
            } finally {
                connection.disconnect();
            }
            StringBuilder actualHash = new StringBuilder(64);
            for (byte value : digest.digest()) actualHash.append(String.format(java.util.Locale.ROOT, "%02x", value & 255));
            PackageInfo candidate = activity.getPackageManager().getPackageArchiveInfo(
                    destination.getAbsolutePath(), PackageManager.GET_SIGNATURES);
            PackageInfo current = installed();
            if (!expectedHash.equalsIgnoreCase(actualHash.toString()) || candidate == null
                    || !current.packageName.equals(candidate.packageName)
                    || candidate.versionCode != version || version <= current.versionCode
                    || candidate.signatures == null || candidate.signatures.length == 0
                    || !signers(current).equals(signers(candidate))) throw new IOException("APK verification failed");
            activity.runOnUiThread(() -> {
                if (!activity.isDestroyed()) openInstaller(true);
            });
        } catch (Exception e) {
            destination.delete();
            finish("下载或校验失败，请重新检查更新");
        }
    }

    private void openInstaller(boolean askPermission) {
        try {
            if (!activity.getPackageManager().canRequestPackageInstalls()) {
                if (askPermission) {
                    awaitingPermission = true;
                    activity.startActivityForResult(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                            Uri.parse("package:" + activity.getPackageName())), INSTALL_PERMISSION);
                    return;
                }
                message("请允许 FinLend 安装更新后重试");
            } else {
                Intent installer = new Intent(Intent.ACTION_VIEW)
                        .setDataAndType(UpdateFiles.URI, UpdateFiles.MIME)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                activity.startActivity(installer);
            }
        } catch (ActivityNotFoundException | SecurityException e) {
            awaitingPermission = false;
            message("系统安装器暂不可用");
        }
        busy = false;
    }

    void resumeInstall() {
        if (!awaitingPermission) return;
        awaitingPermission = false;
        openInstaller(false);
    }

    void close() { executor.shutdownNow(); }

    private void finish(String text) {
        activity.runOnUiThread(() -> {
            busy = false;
            if (!activity.isDestroyed()) message(text);
        });
    }

    private void message(String text) { Toast.makeText(activity, text, Toast.LENGTH_SHORT).show(); }
}
