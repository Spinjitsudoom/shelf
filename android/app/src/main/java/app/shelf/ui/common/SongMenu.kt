package app.shelf.ui.common

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import app.shelf.R
import app.shelf.data.Track
import app.shelf.ui.covers.CaseCover
import app.shelf.ui.covers.fallbackColor
import app.shelf.ui.theme.Shelf

/** What can be done with a song, from anywhere: lists open the song menu through this. */
class SongActions(
    val open: (track: Track, removeFromPlaylist: (() -> Unit)?) -> Unit,
)

val LocalSongActions = compositionLocalOf<SongActions?> { null }

/** One row in the song menu. */
data class MenuItem(val label: String, val icon: Int, val run: () -> Unit)

/** The entries plugins add to a menu (from the server's /api/plugin-actions), each running `run`. */
fun pluginMenuItems(actions: List<app.shelf.data.PluginAction>, run: (app.shelf.data.PluginAction) -> Unit): List<MenuItem> =
    actions.map { a -> MenuItem(a.label, app.shelf.R.drawable.ic_sparkle) { run(a) } }

/** The song menu: the song at the top, then what can be done with it. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SongMenu(track: Track, coverUrl: String?, items: List<MenuItem>, onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = Shelf.colors.sleeve) {
        Column(Modifier.navigationBarsPadding().padding(bottom = 10.dp)) {
            Row(Modifier.padding(horizontal = 20.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                CaseCover(coverUrl, track.album, fallbackColor(track.album), Modifier.size(52.dp))
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text(track.title, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text("${track.artist}, ${track.album}", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            HorizontalDivider(color = Shelf.colors.rule, modifier = Modifier.padding(vertical = 6.dp))
            items.forEach { item ->
                Row(Modifier.fillMaxWidth().clickable { onDismiss(); item.run() }.padding(horizontal = 20.dp, vertical = 13.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Icon(painterResource(item.icon), null, tint = Shelf.colors.ink2, modifier = Modifier.size(22.dp))
                    Spacer(Modifier.width(18.dp))
                    Text(item.label, style = MaterialTheme.typography.bodyLarge, color = Shelf.colors.ink)
                }
            }
            Spacer(Modifier.height(4.dp))
        }
    }
}

/** Plugins' menu entries by kind (song, album, artist, playlist), and how to run one; AppNav provides it. */
class PluginMenus(val actions: Map<String, List<app.shelf.data.PluginAction>> = emptyMap(),
                  val run: (app.shelf.data.PluginAction, on: String, id: Int?, name: String?) -> Unit = { _, _, _, _ -> },
                  val refresh: () -> Unit = {})  // ask for the entries again (a plugin was just turned on or off)

val LocalPluginMenus = compositionLocalOf { PluginMenus() }

/**
 * A page's plugin entries (an album's, artist's or playlist's), behind one button beside its others,
 * like the web's menus. Nothing when no plugin offers any.
 */
@Composable
fun PluginActionsButton(on: String, id: Int? = null, name: String? = null) {
    val menus = LocalPluginMenus.current
    val list = menus.actions[on].orEmpty()
    if (list.isEmpty()) return
    var open by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }
    androidx.compose.foundation.layout.Box {
        androidx.compose.material3.OutlinedIconButton(onClick = { open = true }) {
            Icon(painterResource(R.drawable.ic_sparkle), "Plugins", tint = Shelf.colors.ink)
        }
        androidx.compose.material3.DropdownMenu(open, { open = false }, containerColor = Shelf.colors.sleeve) {
            list.forEach { a ->
                androidx.compose.material3.DropdownMenuItem({ Text(a.label) }, { open = false; menus.run(a, on, id, name) })
            }
        }
    }
}
