import webview
import os
import sys
from bridge import BellaBridge

def setup_permissions(window):
    def _on_loaded():
        try:
            import clr
            from webview.util import interop_dll_path
            clr.AddReference(interop_dll_path('Microsoft.Web.WebView2.Core.dll'))
            from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState

            def on_permission_requested(sender, args):
                kind = str(args.PermissionKind)
                if kind in ('Microphone', 'Camera', 'OtherSensors', 'Geolocation'):
                    args.State = CoreWebView2PermissionState.Allow
                    args.Handled = True

            if hasattr(window, 'native') and hasattr(window.native, 'webview') and getattr(window.native.webview, 'CoreWebView2', None):
                window.native.webview.CoreWebView2.PermissionRequested += on_permission_requested
        except Exception as e:
            print(f"Notice: Could not configure WebView2 permissions: {e}")

    window.events.loaded += _on_loaded

def main():
    bridge = BellaBridge()
    
    # Connect to server on startup (optional, we can also let JS trigger it, but this pre-warms it)
    bridge.connect()
    
    if getattr(sys, 'frozen', False):
        base_dir = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    frontend_dir = os.path.join(base_dir, "frontend")
    index_path = os.path.join(frontend_dir, "index.html")
    
    window = webview.create_window(
        "Bella — AI Companion",
        url=index_path,
        js_api=bridge,
        width=1100,
        height=750,
        min_size=(800, 600),
        background_color="#1a1a2e",
    )
    
    webview.start(setup_permissions, window, debug=False)

if __name__ == "__main__":
    main()
