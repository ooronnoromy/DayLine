package com.dayline.app;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;
import android.window.OnBackInvokedDispatcher;

/** Your Dayline website, plus the alarms. */
public class MainActivity extends Activity {
    private static final int PICK = 1;
    private static final Uri HOME = Uri.parse(BuildConfig.URL);
    private WebView web;
    private FrameLayout frame;
    private ValueCallback<Uri[]> picking;

    @Override
    @SuppressLint("SetJavaScriptEnabled")
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        frame = new FrameLayout(this);
        frame.setBackgroundColor(getColor(R.color.cream));
        Look.keepInside(frame, 0);
        frame.addView(web);
        setContentView(frame);
        web.setBackgroundColor(getColor(R.color.cream));
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setUserAgentString(settings.getUserAgentString() + " DaylineApp/" + BuildConfig.VERSION_NAME);
        web.setWebViewClient(new Pages());
        web.setWebChromeClient(new Files());
        web.setDownloadListener((url, agent, disposition, type, size) -> download(url, agent, disposition, type));
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
        }
        if (state == null || web.restoreState(state) == null) web.loadUrl(BuildConfig.URL + "/");
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        web.saveState(state);
    }

    @Override
    protected void onPause() {
        super.onPause();
        CookieManager.getInstance().flush();
    }

    @Override
    protected void onDestroy() {
        frame.removeAllViews();
        web.destroy();
        super.onDestroy();
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        back();
    }

    private void back() {
        if (web.canGoBack()) web.goBack(); else moveTaskToBack(true);
    }

    private static boolean ours(Uri url) {
        return HOME.getScheme().equals(url.getScheme()) && HOME.getAuthority().equals(url.getAuthority());
    }

    private void outside(Uri url) {
        String kind = String.valueOf(url.getScheme());
        if (!kind.equals("https") && !kind.equals("http") && !kind.equals("mailto") && !kind.equals("tel")) return;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, url).addCategory(Intent.CATEGORY_BROWSABLE));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, "No app can open this.", Toast.LENGTH_SHORT).show();
        }
    }

    private void download(String url, String agent, String disposition, String type) {
        Uri from = Uri.parse(url);
        if (!ours(from)) {
            outside(from);
            return;
        }
        String name = URLUtil.guessFileName(url, disposition, type);
        getSystemService(DownloadManager.class).enqueue(new DownloadManager.Request(from)
                .addRequestHeader("Cookie", CookieManager.getInstance().getCookie(url))
                .addRequestHeader("User-Agent", agent).setTitle(name).setMimeType(type)
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name));
        Toast.makeText(this, "Saving to Downloads", Toast.LENGTH_SHORT).show();
    }

    private class Pages extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            if (!request.isForMainFrame() || ours(url)) return false;
            if ("dayline".equals(url.getScheme())) {
                startActivity(new Intent(MainActivity.this, SetupActivity.class));
            } else {
                outside(url);
            }
            return true;
        }

        @Override
        public void onPageFinished(WebView view, String address) {
            Uri url = Uri.parse(address);
            if (!ours(url)) return;
            view.evaluateJavascript("getComputedStyle(document.body).backgroundColor", MainActivity.this::paint);
            String path = String.valueOf(url.getPath());
            if (path.startsWith("/accounts/login")) {
                Alarms.forget(MainActivity.this);
                return;
            }
            String cookie = CookieManager.getInstance().getCookie(BuildConfig.URL);
            if (cookie == null || !cookie.contains("sessionid=") || path.startsWith("/accounts/")) return;
            Alarms.sync(MainActivity.this, cookie, null);
            if (!getPreferences(MODE_PRIVATE).getBoolean("setup", false)) {
                getPreferences(MODE_PRIVATE).edit().putBoolean("setup", true).apply();
                if (!SetupActivity.ready(MainActivity.this)) {
                    startActivity(new Intent(MainActivity.this, SetupActivity.class));
                }
            }
        }
    }

    /** The edges of the screen follow the page, also in the dark theme. */
    @SuppressWarnings("deprecation")
    private void paint(String css) {
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("rgb\\((\\d+), (\\d+), (\\d+)\\)").matcher(css);
        if (!m.find()) return;
        int color = Color.rgb(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)), Integer.parseInt(m.group(3)));
        frame.setBackgroundColor(color);
        getWindow().getDecorView().setSystemUiVisibility(Color.luminance(color) > .4
                ? View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR : 0);
    }

    private class Files extends WebChromeClient {
        @Override
        @SuppressWarnings("deprecation")
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> done, FileChooserParams wanted) {
            if (picking != null) picking.onReceiveValue(null);
            picking = done;
            try {
                startActivityForResult(wanted.createIntent(), PICK);
            } catch (ActivityNotFoundException e) {
                picking = null;
                return false;
            }
            return true;
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != PICK || picking == null) return;
        picking.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
        picking = null;
    }
}
