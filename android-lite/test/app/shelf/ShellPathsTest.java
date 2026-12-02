package app.shelf;

/**
 * ShellPaths on its own (plain Java, no Android): build.sh runs it before building, or by hand:
 *   javac -d /tmp/lite-test app/src/main/java/app/shelf/ShellPaths.java test/app/shelf/ShellPathsTest.java
 *   java -cp /tmp/lite-test app.shelf.ShellPathsTest
 */
public final class ShellPathsTest {
    private static int failures = 0;

    private static void check(boolean want, String base, String path) {
        if (ShellPaths.isShell(base, path) != want) {
            failures++;
            System.err.println("FAIL: isShell(" + base + ", " + path + ") should be " + want);
        }
    }

    public static void main(String[] args) {
        // the shell's own files, at the top
        for (String p : new String[] {"/", "/index.html", "/style.css", "/manifest.webmanifest", "/sw.js", "/whatsnew.json",
                                      "/js/main.js", "/js/bridge.js", "/fonts/fonts.css", "/fonts/archivo-latin.woff2",
                                      "/icons/icon.svg", "/sounds/sting.m4a"}) {
            check(true, "", p);
            check(true, "/", p);
        }
        // never a plugin's pages, the frame host page, or the script sealed pages load
        for (String p : new String[] {"/plugins/flip-side/~abc123/index.html", "/plugins/flip-side/index.html",
                                      "/plugins/flip-side/theme.css", "/plugin-frame.html", "/js/shelf-page.js",
                                      "/api/albums", "/share.html", "/js/", "/js/../plugins/x/~s/a.html",
                                      "/js//x.js", "/rest/ping.view", "/something.html", "", null}) {
            check(false, "", p);
        }
        // a server under a folder: only that folder's shell
        check(true, "/music", "/music/");
        check(true, "/music/", "/music/js/main.js");
        check(false, "/music", "/js/main.js");
        check(false, "/music", "/musicx/js/main.js");
        check(false, "/music", "/music/plugins/x/~s/index.html");
        check(false, "/music", "/music/plugin-frame.html");
        check(false, "/music", "/music/js/shelf-page.js");
        if (failures > 0) {
            System.err.println(failures + " failed");
            System.exit(1);
        }
        System.out.println("ShellPathsTest: all passed");
    }
}
