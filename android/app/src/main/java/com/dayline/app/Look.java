package com.dayline.app;

import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.TextView;

/** The few looks that the app's own two screens share. */
final class Look {
    private Look() {}

    static int dp(Context c, int size) {
        return Math.round(size * c.getResources().getDisplayMetrics().density);
    }

    static TextView text(Context c, int size, int color) {
        TextView view = new TextView(c);
        view.setTextSize(size);
        view.setTextColor(color);
        return view;
    }

    static Button button(Context c, String text, int back, int front) {
        Button button = new Button(c);
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(back);
        shape.setCornerRadius(dp(c, 48));
        button.setBackground(shape);
        button.setText(text);
        button.setTextColor(front);
        button.setAllCaps(false);
        button.setTextSize(17);
        return button;
    }

    /** Keep the content away from the camera, the system bars and the keyboard. */
    @SuppressWarnings("deprecation")
    static void keepInside(View view, int extra) {
        int more = dp(view.getContext(), extra);
        view.setOnApplyWindowInsetsListener((v, in) -> {
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets i = in.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(i.left + more, i.top + more, i.right + more, i.bottom + more);
                return WindowInsets.CONSUMED;
            }
            v.setPadding(in.getSystemWindowInsetLeft() + more, in.getSystemWindowInsetTop() + more,
                    in.getSystemWindowInsetRight() + more, in.getSystemWindowInsetBottom() + more);
            return in.consumeSystemWindowInsets();
        });
    }
}
