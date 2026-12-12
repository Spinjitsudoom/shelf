package app.shelf.ui.settings

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import kotlinx.coroutines.launch
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.foundation.background
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.shelf.AppContainer
import app.shelf.R
import app.shelf.settings.Settings
import app.shelf.ui.theme.Shelf

private val QUALITIES = listOf("original" to "Original", "veryhigh" to "320 kbps", "high" to "192 kbps", "normal" to "128 kbps", "low" to "96 kbps")

@Composable
fun SettingsScreen(container: AppContainer, appVersion: String, onChangeServer: () -> Unit, onSignOut: () -> Unit, onBack: () -> Unit,
                   onAdmin: () -> Unit = {}, onEqualizer: () -> Unit = {}, onProfile: (Int) -> Unit = {}, onConnectedApps: () -> Unit = {},
                   onPluginPage: (String, String) -> Unit = { _, _ -> }, say: (String) -> Unit = {}, onStore: (() -> Unit)? = null) {
    val me by produceState<app.shelf.data.User?>(null, container.store.server) { value = runCatching { container.api?.session()?.user }.getOrNull() }
    val admin = me?.admin == true
    val s by container.settings.settings.collectAsStateWithLifecycle()
    val serverVersion by produceState("", container.store.server) { value = runCatching { container.api?.ping() ?: "" }.getOrDefault("") }
    fun set(t: (Settings) -> Settings) = container.settings.update(t)
    LazyColumn(Modifier.fillMaxSize().testTag("settings")) {
        item {
            Row(Modifier.statusBarsPadding().padding(start = 4.dp, top = 6.dp, end = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = onBack) { Icon(painterResource(R.drawable.ic_back), "Back", tint = Shelf.colors.ink) }
                Text("Settings", style = MaterialTheme.typography.displaySmall, color = Shelf.colors.ink)
            }
        }
        // The same groups, in the same order, as Settings on the web.
        item { Section("Account") }
        item {
            Column(Modifier.padding(horizontal = 20.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Signed in as ${container.store.username ?: "—"} on ${container.store.server?.replaceFirst(Regex("^https?://"), "") ?: "—"}",
                    style = MaterialTheme.typography.bodyMedium, color = Shelf.colors.ink2)
                me?.let { u -> OutlinedButton(onClick = { onProfile(u.id) }) { Text("Your profile", color = Shelf.colors.ink) } }
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedButton(onClick = onChangeServer) { Text("Change server", color = Shelf.colors.ink) }
                    OutlinedButton(onClick = onSignOut) { Text("Sign out", color = Shelf.colors.ink) }
                }
                // Admins: users, adding music, CD ripping, requests and server updates, from the web app.
                // (Asking for music is on Home.)
                if (admin) OutlinedButton(onClick = onAdmin) { Text("Admin dashboard", color = Shelf.colors.ink) }
            }
        }
        item { Section("Privacy and sharing") }
        item { ShareActivity(container) }
        item { Toggle("Private session", "Songs you play on this device still count for you (history, Home, your mixes) but nobody else sees them, and they aren't sent to Last.fm or ListenBrainz.", s.privateSession) { v -> set { it.copy(privateSession = v) } } }
        item { Section("Connected apps") }
        item {
            Row(Modifier.fillMaxWidth().clickable(onClick = onConnectedApps).padding(horizontal = 20.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("ListenBrainz, Last.fm and other apps", style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink)
                    Text("Keep a record of what you play, play from Subsonic apps like Symfonium, and API keys.",
                        style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
                }
            }
        }
        item { Section("Audio quality", PHONE) }
        item { Choice("Quality on Wi-Fi", "Original sends your files as they are.", s.wifiQuality, QUALITIES) { v -> set { it.copy(wifiQuality = v) } } }
        item {
            Choice("Quality on mobile data", "Original sends your files as they are. Automatic makes lossless files smaller to save data.", s.dataQuality,
                QUALITIES.take(1) + ("auto" to "Automatic") + QUALITIES.drop(1)) { v -> set { it.copy(dataQuality = v) } }
        }
        item { Section("Playback", PHONE) }
        item { Toggle("Autoplay", "When the music runs out, carry on with similar songs.", s.autoplay) { v -> set { it.copy(autoplay = v) } } }
        item {
            Choice("Crossfade", "Songs fade into each other. Playlists with Mix on blend in their own way.", s.crossfade.toString(),
                listOf("0" to "Off") + listOf(2, 4, 6, 8, 10, 12).map { "$it" to "$it s" }) { v -> set { it.copy(crossfade = v.toInt()) } }
        }
        if (s.crossfade > 0) item {
            Toggle("Crossfade albums too", "Off keeps albums played in order seamless, as they were made.", s.crossfadeAlbums) { v -> set { it.copy(crossfadeAlbums = v) } }
        }
        item { Section("Your genres") }
        item {
            val a = container.api
            GenresSettings(load = { a?.genres() }, save = { picks -> a!!.saveGenres(picks) })
        }
        item { Section("Sound", PHONE) }
        item { Toggle("Even out volume", "Songs play at the same loudness, as on the web.", s.normalize) { v -> set { it.copy(normalize = v) } } }
        if (s.normalize) item {
            Segmented("Loudness", s.loudness, listOf("quiet" to "Quiet", "normal" to "Normal", "loud" to "Loud")) { v -> set { it.copy(loudness = v) } }
        }
        item {
            Row(Modifier.fillMaxWidth().clickable(onClick = onEqualizer).padding(horizontal = 20.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Equalizer", style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink)
                    Text(if (s.eqEnabled) s.eqPreset else "Off", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
                }
            }
        }
        item { Section("Downloads", PHONE) }
        item { Choice("Download quality", "For albums and playlists you download. Original keeps your files as they are.", s.downloadQuality, QUALITIES) { v -> set { it.copy(downloadQuality = v) } } }
        item { Section("Display", PHONE) }
        item { Segmented("Appearance", s.theme, listOf("dark" to "Dark", "light" to "Light", "system" to "Phone")) { v -> set { it.copy(theme = v) } } }
        item {
            // Colours from a theme plugin (the server's), kept with this phone's settings so they work offline too.
            val themes by produceState(emptyList<app.shelf.data.PluginTheme>(), container.store.server) {
                value = runCatching { container.api?.pluginThemes() }.getOrNull() ?: emptyList()
            }
            // The kept one is offered even when the server's list didn't come (offline), so "Shelf" is always there to go back to.
            val offered = themes + listOfNotNull(s.pluginTheme?.takeIf { k -> themes.none { it.plugin == k.plugin } })
            if (offered.isNotEmpty()) Choice("Theme", "Colours from a theme plugin, for this phone.", s.pluginTheme?.plugin ?: "",
                listOf("" to "Shelf") + offered.map { it.plugin to it.name }) { v -> set { st -> st.copy(pluginTheme = offered.find { it.plugin == v }) } }
        }
        item { Segmented("Shelf", s.format, listOf("cd" to "CDs", "vinyl" to "Vinyl")) { v -> set { it.copy(format = v) } } }
        item { Toggle("Spin the disc", "The CD or record turns on Now Playing while the music plays.", s.spinDisc) { v -> set { it.copy(spinDisc = v) } } }
        item {
            if (s.spinDisc && app.shelf.ui.player.reduceMotion()) Toggle("Spin anyway",
                "This phone has animations turned off, so the disc stays still. Turn this on to let it turn anyway.", s.spinAnyway) { v -> set { it.copy(spinAnyway = v) } }
        }
        item { Section("This device") }
        item { DeviceName(s.deviceName) { v -> set { it.copy(deviceName = v) } } }
        item { Section("Plugins") }
        item {
            val a = container.api
            val menus = app.shelf.ui.common.LocalPluginMenus.current
            PluginSettings(load = { a?.plugins() ?: emptyList() },
                save = { id, on, values -> a!!.setMyPlugin(id, on, values).also { if (on != null) menus.refresh() } },
                approve = { id, on, names -> a!!.setMyPlugin(id, on, approve = names).also { menus.refresh() } },
                onPage = onPluginPage, say = say, address = { path -> a?.address(path) ?: path },
                remove = { id -> a!!.dropPlugin(id); menus.refresh() }, onStore = onStore.takeIf { a != null },
                hiddenPanels = { a?.hiddenPanels() ?: emptyList() }, showPanel = { plugin, kind -> a!!.hidePanel(plugin, kind, false) },
                playlists = { a?.playlists() }, playlistCover = { c -> a?.coverUrl(c.albumId, c.cover, 96) })
        }
        item { Section("About") }
        item {
            Text("Shelf for Android $appVersion" + if (serverVersion.isNotEmpty()) ", server $serverVersion" else "",
                style = MaterialTheme.typography.bodyMedium, color = Shelf.colors.ink2, modifier = Modifier.padding(horizontal = 20.dp, vertical = 8.dp))
            UpdateCheck(container)
            var notes by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(emptyList<app.shelf.whatsnew.Release>()) }
            OutlinedButton(onClick = { notes = container.whatsNew.all().take(3) }, modifier = Modifier.padding(horizontal = 20.dp, vertical = 8.dp)) {
                Text("What’s new", color = Shelf.colors.ink)
            }
            if (notes.isNotEmpty()) app.shelf.whatsnew.WhatsNewDialog(notes, admin, { notes = emptyList() }, heading = if (notes.size > 1) "What’s new" else null)
            Spacer(Modifier.height(32.dp))
        }
    }
}

/** Said beside a group whose settings only change this phone. */
private const val PHONE = "This device only"

@Composable
private fun Section(title: String, scope: String? = null) {
    Column(Modifier.padding(top = 18.dp).testTag("group-$title")) {
        HorizontalDivider(color = Shelf.colors.rule)
        Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 16.dp, top = 16.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(title, style = MaterialTheme.typography.titleLarge, color = Shelf.colors.ink, modifier = Modifier.weight(1f))
            if (scope != null) Text(scope, style = MaterialTheme.typography.labelMedium, color = Shelf.colors.ink2,
                modifier = Modifier.testTag("scope-$title").clip(androidx.compose.foundation.shape.RoundedCornerShape(50))
                    .background(Shelf.colors.sleeve).padding(horizontal = 10.dp, vertical = 3.dp))
        }
    }
}

@Composable
private fun Toggle(title: String, hint: String, on: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().clickable { onChange(!on) }.padding(horizontal = 20.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink)
            Text(hint, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
        }
        Switch(on, onChange, colors = SwitchDefaults.colors(checkedTrackColor = Shelf.colors.cobalt, checkedThumbColor = Shelf.colors.cobaltInk))
    }
}

@Composable
private fun Segmented(title: String, value: String, options: List<Pair<String, String>>, onChange: (String) -> Unit) {
    Column(Modifier.padding(horizontal = 20.dp, vertical = 10.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink, modifier = Modifier.padding(bottom = 8.dp))
        SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
            options.forEachIndexed { i, (key, label) ->
                SegmentedButton(selected = value == key, onClick = { onChange(key) }, shape = SegmentedButtonDefaults.itemShape(i, options.size),
                    colors = SegmentedButtonDefaults.colors(activeContainerColor = Shelf.colors.cobalt, activeContentColor = Shelf.colors.cobaltInk,
                        inactiveContainerColor = Shelf.colors.tray, inactiveContentColor = Shelf.colors.ink)) { Text(label) }
            }
        }
    }
}

@Composable
private fun Choice(title: String, hint: String, value: String, options: List<Pair<String, String>>, onChange: (String) -> Unit) {
    Column(Modifier.padding(horizontal = 20.dp, vertical = 10.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink)
        Text(hint, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
        Spacer(Modifier.height(8.dp))
        androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            options.forEach { (key, label) ->
                androidx.compose.material3.FilterChip(selected = value == key, onClick = { onChange(key) }, label = { Text(label) },
                    colors = androidx.compose.material3.FilterChipDefaults.filterChipColors(selectedContainerColor = Shelf.colors.cobalt,
                        selectedLabelColor = Shelf.colors.cobaltInk, labelColor = Shelf.colors.ink))
            }
        }
    }
}

/** "Check for updates": asks GitHub now, and offers to install a newer Shelf. */
@Composable
private fun UpdateCheck(container: app.shelf.AppContainer) {
    val context = androidx.compose.ui.platform.LocalContext.current
    if (!app.shelf.update.Updater.enabled(context)) return
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    var busy by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }
    var result by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf<app.shelf.update.UpdateResult?>(null) }
    Row(Modifier.padding(horizontal = 20.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        when (val r = result) {
            is app.shelf.update.UpdateResult.Ready -> androidx.compose.material3.Button(onClick = {
                context.startActivity(android.content.Intent(context, app.shelf.update.UpdateActivity::class.java).setAction(app.shelf.update.UpdateActivity.ACTION_INSTALL))
            }) { Text("Install Shelf ${r.version}") }
            else -> OutlinedButton(enabled = !busy, onClick = {
                busy = true
                scope.launch { result = app.shelf.update.Updater(context.applicationContext, container.plainHttp).check(force = true); busy = false }
            }) { Text(if (busy) "Checking…" else "Check for updates", color = Shelf.colors.ink) }
        }
        when (val r = result) {
            app.shelf.update.UpdateResult.UpToDate -> Text("You have the latest version.", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
            is app.shelf.update.UpdateResult.Failed -> Text(r.message, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
            else -> {}
        }
    }
}

/** This phone's name in your other devices' lists (empty: the phone's own name). */
@Composable
private fun DeviceName(value: String, onChange: (String) -> Unit) {
    var text by androidx.compose.runtime.saveable.rememberSaveable(value) { androidx.compose.runtime.mutableStateOf(value) }
    Column(Modifier.padding(horizontal = 20.dp, vertical = 10.dp)) {
        Text("This phone's name", style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink)
        Text("How it shows up when you pick where the music plays.", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
        androidx.compose.material3.OutlinedTextField(text, { text = it.take(60) }, singleLine = true, placeholder = { Text("The phone's own name") },
            modifier = Modifier.fillMaxWidth().padding(top = 6.dp).onFocusChanged { if (!it.isFocused && text != value) onChange(text.trim()) },
            keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(imeAction = androidx.compose.ui.text.input.ImeAction.Done),
            keyboardActions = androidx.compose.foundation.text.KeyboardActions(onDone = { onChange(text.trim()) }))
    }
}

/** Whether people on this server see what you play (friend activity, and Blends with you). Kept on the server, for all your devices. */
@Composable
private fun ShareActivity(container: AppContainer) {
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    var on by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf<Boolean?>(null) }
    androidx.compose.runtime.LaunchedEffect(Unit) { on = runCatching { container.api?.session()?.user?.shareActivity }.getOrNull() }
    val value = on ?: return
    Toggle("Share what I play", "People on this server see it in friend activity, and can make a Blend with you.", value) { v ->
        on = v
        scope.launch { if (runCatching { container.api?.setShareActivity(v) }.isFailure) on = !v }
    }
}
