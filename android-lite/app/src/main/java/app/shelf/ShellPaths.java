package app.shelf;

/**
 * Which of the server's addresses are the web app's own shell files, the only ones ShellCache
 * fetches itself and keeps for offline use. Plain Java (no Android), so it's tested on its own:
 * see android-lite/test/ShellPathsTest.java.
 *
 * Anything else goes to the web view as usual, with the server's own headers. Above all a plugin's
 * pages (/plugins/…, sealed by their Content-Security-Policy and signed for an hour), the frame host
 * page (plugin-frame.html) and the script sealed pages load (js/shelf-page.js) are never fetched or
 * kept here: a copy without the server's headers would no longer be sealed.
 */
final class ShellPaths {
    private ShellPaths() { }

    private static final String[] FILES = {
        "/", "/index.html", "/style.css", "/manifest.webmanifest", "/sw.js", "/whatsnew.json",
    };
    private static final String[] FOLDERS = { "/js/", "/fonts/", "/icons/", "/sounds/" };
    private static final String[] NEVER = { "/js/shelf-page.js" };

    /**
     * Whether `path` (the request's decoded path) is one of the shell's files on a server whose
     * address has the path `base` ("" or "/" at the top, "/music" under a folder).
     */
    static boolean isShell(String base, String path) {
        if (path == null) return false;
        String b = base == null ? "" : base;
        while (b.endsWith("/")) b = b.substring(0, b.length() - 1);
        if (!b.isEmpty()) {
            if (!path.startsWith(b + "/")) return false;
            path = path.substring(b.length());
        }
        if (path.contains("..") || path.contains("\\") || path.contains("//")) return false;
        for (String n : NEVER) if (path.equals(n)) return false;
        for (String f : FILES) if (path.equals(f)) return true;
        for (String d : FOLDERS) if (path.startsWith(d) && path.length() > d.length()) return true;
        return false;
    }
}
