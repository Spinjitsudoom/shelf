package app.shelf.ui.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.TextButton
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.ui.text.style.TextOverflow
import app.shelf.data.CoverRef
import app.shelf.data.HiddenPanel
import app.shelf.data.PlaylistSummary
import app.shelf.ui.common.MosaicCover
import app.shelf.ui.common.plural
import app.shelf.ui.covers.albumColor
import app.shelf.data.PluginField
import app.shelf.data.PluginInfo
import app.shelf.data.PluginPermission
import app.shelf.data.ShelfError
import app.shelf.ui.theme.Shelf
import coil3.compose.AsyncImage
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.jsonPrimitive

/**
 * Settings → Plugins: the plugins on for this server, each with this person's own switch and a
 * native settings form drawn from the plugin's fields (text, secret, number, switch, choice,
 * multiline). Secrets never come back from the server: a saved one shows as "Saved: type to
 * change it", and leaving it empty keeps it. No plugins (or an older server): a word on where they come from.
 * Each shows its picture and tags; `address` makes a picture on the server ("/api/plugin-icons/…") whole.
 */
@Composable
fun PluginSettings(load: suspend () -> List<PluginInfo>, save: suspend (id: String, on: Boolean?, values: Map<String, JsonElement>?) -> PluginInfo,
                   onPage: (id: String, page: String) -> Unit, say: (String) -> Unit = {}, address: (String) -> String = { it },
                   remove: suspend (id: String) -> Unit = {}, onStore: (() -> Unit)? = null,
                   /** Turn on and/or allow these permissions (the person said OK to what the server asked). */
                   approve: suspend (id: String, on: Boolean?, names: List<String>) -> PluginInfo = { _, _, _ -> error("no") },
                   /** The panels this person hid ("Hide on albums"…), and showing one again. */
                   hiddenPanels: suspend () -> List<HiddenPanel> = { emptyList() },
                   showPanel: suspend (plugin: String, kind: String) -> Unit = { _, _ -> },
                   /** The person's playlists, for a playlists setting (toolkit 1.5), and a cover's address. */
                   playlists: suspend () -> List<PlaylistSummary>? = { null },
                   playlistCover: (CoverRef) -> String? = { null }) {
    var list by remember { mutableStateOf<List<PluginInfo>?>(null) }
    var hidden by remember { mutableStateOf(emptyList<HiddenPanel>()) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) { hidden = runCatching { hiddenPanels() }.getOrDefault(emptyList()) }
    // The plugin being asked about, what it wants, and whether the person was turning it on (else: allowing more).
    var asking by remember { mutableStateOf<Triple<PluginInfo, List<PluginPermission>, Boolean>?>(null) }
    var failed by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { list = runCatching { load() }.onFailure { failed = true }.getOrDefault(emptyList()) }
    val items = list ?: return
    if (failed) {  // an older server answers "none" (ShelfApi.plugins), so this is a real failure
        Text("Couldn’t load plugins. Check the connection and come back.", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2,
            modifier = Modifier.padding(horizontal = 20.dp, vertical = 10.dp))
        return
    }
    // The store (the server's page, in the app): where each person installs plugins for themselves.
    @Composable
    fun StoreRow() = Column(Modifier.padding(horizontal = 20.dp, vertical = 10.dp)) {
        Text(if (items.isEmpty()) "No plugins yet" else "Plugin store", style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink)
        Text(if (items.isEmpty()) "Plugins add new things to Shelf: rows on Home, entries in menus, colour themes and more. Install the ones you want from the plugin store; they’re yours, on every device."
            else "Find more plugins, reviewed before they were listed.", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
        if (onStore != null) Button(onClick = onStore, modifier = Modifier.padding(top = 8.dp).testTag("plugin-store"),
            colors = ButtonDefaults.buttonColors(containerColor = Shelf.colors.cobalt, contentColor = Shelf.colors.cobaltInk)) { Text("Open the plugin store") }
    }
    if (items.isEmpty()) { StoreRow(); return }
    fun replace(got: PluginInfo) { list = list?.map { if (it.id == got.id) got else it } }
    // Loaded once, when a plugin that's on has a playlists setting.
    var pls by remember { mutableStateOf<List<PlaylistSummary>?>(null) }
    var plsFailed by remember { mutableStateOf(false) }
    val needsPlaylists = items.any { p -> p.on && p.settings.any { it.type == "playlists" } }
    LaunchedEffect(needsPlaylists) {
        if (needsPlaylists && pls == null) runCatching { playlists() }.onSuccess { if (it == null) plsFailed = true else { pls = it; plsFailed = false } }
            .onFailure { plsFailed = true }
    }
    val choices = PlaylistChoices(pls, plsFailed, playlistCover)
    asking?.let { (p, needs, turningOn) ->
        AlertDialog(onDismissRequest = { asking = null },
            title = { Text(if (turningOn) "Turn on ${p.name}?" else "Allow ${p.name}?") },
            text = { Column(verticalArrangement = Arrangement.spacedBy(6.dp)) { needs.forEach { Text(it.text) } } },
            confirmButton = { TextButton(onClick = {
                asking = null
                scope.launch {
                    try {
                        replace(approve(p.id, if (turningOn) true else null, needs.map { it.name }))
                        say(if (turningOn) "${p.name} is on for you" else "${p.name} is allowed")
                    } catch (e: ShelfError) { say(e.message ?: "Couldn’t change that") }
                }
            }, modifier = Modifier.testTag("plugin-allow")) { Text("Allow") } },
            dismissButton = { TextButton(onClick = { asking = null }) { Text("Cancel") } })
    }
    Column {
        StoreRow()
        items.forEach { p ->
            PluginEntry(p, address, choices, onSwitch = { on ->
                scope.launch {
                    try { replace(save(p.id, on, null)); say(if (on) "${p.name} is on for you" else "${p.name} is off") }
                    catch (e: ShelfError.PluginNeedsApproval) { asking = Triple(p, e.needs, true) }
                    catch (e: ShelfError) { say(e.message ?: "Couldn’t change that") }
                }
            }, onAllow = { asking = Triple(p, p.wants, false) }, hidden = hidden.filter { it.plugin == p.id }.map { it.kind }, onShow = { kind ->
                scope.launch {
                    try {
                        showPanel(p.id, kind)
                        hidden = hidden.filterNot { it.plugin == p.id && it.kind == kind }
                        say("${p.name} shows on ${app.shelf.ui.web.panelPlaces(kind)} again")
                    } catch (e: ShelfError) { say(e.message ?: "Couldn’t change that") }
                }
            }, onSave = { values ->
                scope.launch {
                    try { replace(save(p.id, null, values)); say("Saved") } catch (e: ShelfError) { say(e.message ?: "Couldn’t save that") }
                }
            }, onPage = { onPage(p.id, it) }, onRemove = {
                scope.launch {
                    try { remove(p.id); list = list?.filter { it.id != p.id }; say("Removed ${p.name}. Your settings for it are kept if you install it again.") }
                    catch (e: ShelfError) { say(e.message ?: "Couldn’t remove that") }
                }
            })
        }
    }
}

@Composable
private fun Tag(text: String) = Text(text, style = MaterialTheme.typography.labelMedium, color = Shelf.colors.cobaltInk,
    modifier = Modifier.clip(RoundedCornerShape(50)).background(Shelf.colors.cobalt).padding(horizontal = 10.dp, vertical = 3.dp))

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun PluginEntry(p: PluginInfo, address: (String) -> String, choices: PlaylistChoices, onSwitch: (Boolean) -> Unit, onSave: (Map<String, JsonElement>) -> Unit,
                       onPage: (String) -> Unit, onRemove: () -> Unit, onAllow: () -> Unit = {},
                       hidden: List<String> = emptyList(), onShow: (kind: String) -> Unit = {}) {
    // Plugins from the store are each person's: installed in the store, removed here.
    val mine = p.source == "store" && !p.everyone
    Column(Modifier.padding(horizontal = 20.dp, vertical = 10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            // Its picture: its own icon.png on the server ("/api/…", made whole by `address`), or the store's.
            p.icon?.takeIf { it.isNotBlank() }?.let { icon ->
                AsyncImage(if (icon.startsWith("/")) address(icon) else icon, null, contentScale = ContentScale.Crop,
                    modifier = Modifier.align(Alignment.Top).size(40.dp).clip(RoundedCornerShape(10.dp)).background(Shelf.colors.sleeve)
                        .testTag("plugin-icon-${p.id}"))
                Spacer(Modifier.width(12.dp))
            }
            Column(Modifier.weight(1f)) {
                Text(p.name, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink)
                if (p.summary.isNotBlank()) Text(p.summary, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
                if (p.whatItUses.isNotBlank()) Text("It uses: ${p.whatItUses}", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
                p.error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = androidx.compose.ui.graphics.Color(0xffc92a2a)) }
                if (p.tags.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp),
                    modifier = Modifier.padding(top = 6.dp)) { p.tags.forEach { Tag(it) } }
            }
            Spacer(Modifier.width(12.dp))
            if (mine) OutlinedButton(onClick = onRemove, modifier = Modifier.testTag("plugin-remove-${p.id}")) { Text("Remove", color = Shelf.colors.ink) }
            else if (p.personal) Switch(p.on, onSwitch, modifier = Modifier.testTag("plugin-on-${p.id}"),
                colors = SwitchDefaults.colors(checkedTrackColor = Shelf.colors.cobalt, checkedThumbColor = Shelf.colors.cobaltInk))
            else Tag(if (p.theme) "Pick it in Display" else "On for everyone")  // a theme does nothing until it's picked
        }
        if (p.legacy) Text("Made before permissions: it can do everything plugins could before Shelf 1.4.", style = MaterialTheme.typography.bodySmall,
            color = Shelf.colors.ink2, modifier = Modifier.padding(top = 6.dp).testTag("plugin-legacy-${p.id}"))
        else if (p.permissions.isNotEmpty()) Text("It can: ${p.permissions.joinToString(" · ") { it.text }}", style = MaterialTheme.typography.bodySmall,
            color = Shelf.colors.ink2, modifier = Modifier.padding(top = 6.dp).testTag("plugin-perms-${p.id}"))
        if (p.on && p.wants.isNotEmpty()) Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 6.dp)) {
            Text("${p.name} wants to: ${p.wants.joinToString(" · ") { it.text }}", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink,
                modifier = Modifier.weight(1f).testTag("plugin-wants-${p.id}"))
            Spacer(Modifier.width(8.dp))
            OutlinedButton(onClick = onAllow, modifier = Modifier.testTag("plugin-allow-more-${p.id}")) { Text("Allow", color = Shelf.colors.ink) }
        }
        // Its panels hidden with "Hide on albums" (and the rest), kept on the server for every device.
        hidden.forEach { kind ->
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 6.dp)) {
                Text("Hidden on ${app.shelf.ui.web.panelPlaces(kind)}", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2,
                    modifier = Modifier.weight(1f))
                Spacer(Modifier.width(8.dp))
                OutlinedButton(onClick = { onShow(kind) }, modifier = Modifier.testTag("plugin-show-${p.id}-$kind")) {
                    Text("Show again", color = Shelf.colors.ink)
                }
            }
        }
        if (mine && p.theme) Text("Pick it in Settings → Display.", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2,
            modifier = Modifier.padding(top = 6.dp))
        if (p.on && p.settings.isNotEmpty()) PluginForm(p, choices, onSave)
        if (p.on && p.pages.isNotEmpty()) Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
            p.pages.forEach { page ->
                OutlinedButton(onClick = { onPage(page) }) {
                    Text(page.removeSuffix(".html").let { if (it == "index") "Open" else it }, color = Shelf.colors.ink)
                }
            }
        }
    }
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun PluginForm(p: PluginInfo, choices: PlaylistChoices, onSave: (Map<String, JsonElement>) -> Unit) {
    // What's in each field now, as text (switches as "true"/"false"); saveable, so scrolling
    // Settings far enough to drop this item doesn't lose what was typed.
    val text = androidx.compose.runtime.saveable.rememberSaveable(p, saver = androidx.compose.runtime.saveable.mapSaver(
        save = { it.toMap() },
        restore = { saved -> mutableStateMapOf<String, String>().apply { saved.forEach { (k, v) -> put(k, v as String) } } })) {
        mutableStateMapOf<String, String>().apply {
            p.settings.forEach { f ->
                val v = p.values[f.key] ?: f.default
                put(f.key, if (f.type == "secret" || v == null || v is JsonNull) "" else v.jsonPrimitive.content.let { t ->
                    if (f.type == "number") t.removeSuffix(".0") else t })  // 30.0 shows as 30; typing 1.05 stays 1.05
            }
        }
    }
    Column(Modifier.padding(top = 10.dp).fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(Shelf.colors.sleeve).padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        p.settings.forEach { f -> Field(f, text[f.key] ?: "", p.set[f.key] == true, choices) { text[f.key] = it } }
        Button(onClick = { onSave(p.settings.associate { f -> f.key to value(f, text[f.key] ?: "") }) },
            colors = ButtonDefaults.buttonColors(containerColor = Shelf.colors.cobalt, contentColor = Shelf.colors.cobaltInk)) { Text("Save") }
    }
}

/** A field's value as the server takes it: numbers as numbers (blank: back to its default), switches as true/false. */
private fun value(f: PluginField, text: String): JsonElement = when (f.type) {
    "number" -> text.trim().toDoubleOrNull()?.let { JsonPrimitive(it) } ?: JsonNull
    "switch" -> JsonPrimitive(text == "true")
    "playlists" -> JsonArray(pickedIds(text).map { JsonPrimitive(it) })
    else -> JsonPrimitive(text)
}

/** A playlists setting's ids, from the text the server sends ("1,3"). */
private fun pickedIds(text: String): List<Int> = text.split(",").mapNotNull { it.trim().toIntOrNull() }.filter { it > 0 }.distinct()

/** The person's playlists for a playlists setting: `list` is null while loading, or when it couldn't be loaded (`failed`). */
private class PlaylistChoices(val list: List<PlaylistSummary>?, val failed: Boolean, val cover: (CoverRef) -> String?)

/** A playlists setting: the person's playlists to tick, as on the web. Its value stays the id text ("1,3"). */
@Composable
private fun PlaylistPicker(value: String, choices: PlaylistChoices, onChange: (String) -> Unit, modifier: Modifier) {
    val picked = pickedIds(value)
    val list = choices.list
    val note = MaterialTheme.typography.bodySmall
    when {
        list == null -> Text(if (choices.failed) "Couldn’t load your playlists." else "Loading your playlists…", style = note, color = Shelf.colors.ink2)
        list.isEmpty() -> Text("You haven’t made any playlists yet.", style = note, color = Shelf.colors.ink2)
        else -> Column(Modifier.padding(top = 6.dp)) {
            Column(modifier.fillMaxWidth().heightIn(max = 260.dp).clip(RoundedCornerShape(10.dp))
                .border(1.dp, Shelf.colors.rule, RoundedCornerShape(10.dp)).verticalScroll(rememberScrollState()).padding(4.dp)) {
                list.forEach { p ->
                    val on = p.id in picked
                    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp))
                        .clickable { onChange((if (on) picked - p.id else picked + p.id).joinToString(",")) }
                        .padding(vertical = 4.dp).testTag("plugin-pick-${p.id}"), verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(on, null, colors = CheckboxDefaults.colors(checkedColor = Shelf.colors.cobalt))
                        MosaicCover(p.covers.mapNotNull(choices.cover), p.name, albumColor(null, p.name), Modifier.size(36.dp))
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text(p.name, style = MaterialTheme.typography.titleSmall, color = Shelf.colors.ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(plural(p.trackCount, "song"), style = note, color = Shelf.colors.ink2)
                        }
                    }
                }
            }
            Text("${list.count { it.id in picked }} chosen", style = note, color = Shelf.colors.ink2, modifier = Modifier.padding(top = 6.dp))
        }
    }
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun Field(f: PluginField, value: String, hasSecret: Boolean, choices: PlaylistChoices, onChange: (String) -> Unit) {
    val tag = Modifier.testTag("plugin-field-${f.key}")
    Column {
        if (f.type != "switch") Text(f.label, style = MaterialTheme.typography.titleSmall, color = Shelf.colors.ink)
        when (f.type) {
            "switch" -> Row(verticalAlignment = Alignment.CenterVertically) {
                Text(f.label, style = MaterialTheme.typography.titleSmall, color = Shelf.colors.ink, modifier = Modifier.weight(1f))
                Switch(value == "true", { onChange(it.toString()) }, modifier = tag,
                    colors = SwitchDefaults.colors(checkedTrackColor = Shelf.colors.cobalt, checkedThumbColor = Shelf.colors.cobaltInk))
            }
            "choice" -> FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = tag) {
                f.choices.forEach { c ->
                    FilterChip(selected = value == c, onClick = { onChange(c) }, label = { Text(c) },
                        colors = FilterChipDefaults.filterChipColors(selectedContainerColor = Shelf.colors.cobalt, selectedLabelColor = Shelf.colors.cobaltInk))
                }
            }
            "number" -> Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(value, onChange, singleLine = true, modifier = tag.width(120.dp),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                if (f.unit.isNotBlank()) Text("  ${f.unit}", color = Shelf.colors.ink2)
            }
            "secret" -> OutlinedTextField(value, onChange, singleLine = true, modifier = tag.fillMaxWidth(),
                visualTransformation = PasswordVisualTransformation(),
                placeholder = { if (hasSecret) Text("Saved: type to change it") })
            "multiline" -> OutlinedTextField(value, onChange, minLines = 3, modifier = tag.fillMaxWidth())
            "playlists" -> {  // its help goes above the list, as on the web
                if (f.help.isNotBlank() && f.type != "playlists") Text(f.help, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
                PlaylistPicker(value, choices, onChange, tag)
            }
            else -> OutlinedTextField(value, onChange, singleLine = true, modifier = tag.fillMaxWidth())
        }
        if (f.help.isNotBlank() && f.type != "playlists") Text(f.help, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
    }
}
