package app.shelf.ui.browse

import androidx.compose.foundation.clickable
import kotlinx.coroutines.launch
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import app.shelf.R
import app.shelf.data.Activity
import app.shelf.data.Person
import app.shelf.data.ShelfApi
import app.shelf.ui.SignedOutHandler
import app.shelf.ui.common.ArtistAvatar
import app.shelf.ui.common.LoadContent
import app.shelf.ui.common.rememberLoad
import app.shelf.ui.covers.CaseCover
import app.shelf.ui.covers.albumColor
import app.shelf.ui.covers.fallbackColor
import app.shelf.ui.theme.Shelf
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope

private class PeopleData(val activity: List<Activity>, val people: List<Person>, val parties: List<app.shelf.data.PartySummary>)

/** People on this server: what they're playing (friend activity), and a Blend with each of them. */
@Composable
fun PeopleScreen(api: ShelfApi, onBlend: (Int) -> Unit, onAlbum: (Int) -> Unit, onBack: () -> Unit, signedOut: SignedOutHandler,
                 onParty: ((Int) -> Unit)? = null, onProfile: ((Int) -> Unit)? = null) {
    val (state, retry) = rememberLoad("people") {
        coroutineScope {
            val a = async { api.activity() }; val p = async { api.people() }; val g = async { runCatching { api.parties() }.getOrDefault(emptyList()) }
            PeopleData(a.await(), p.await(), g.await())
        }
    }
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    LoadContent(state, retry, signedOut, onBack) { d ->
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                Row(Modifier.statusBarsPadding().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = onBack) { Icon(painterResource(R.drawable.ic_back), "Back", tint = Shelf.colors.ink) }
                    Text("People", style = MaterialTheme.typography.headlineSmall, color = Shelf.colors.ink)
                }
            }
            if (onParty != null) {
                items(d.parties, key = { "party${it.host.id}" }) { g ->
                    Row(Modifier.fillMaxWidth().clickable { onParty(g.host.id) }.padding(horizontal = 16.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Icon(painterResource(R.drawable.ic_artists), null, tint = Shelf.colors.cobalt)
                        Spacer(Modifier.width(14.dp))
                        Column(Modifier.weight(1f)) {
                            Text(if (g.mine) "Your party" else "${g.host.username}’s party", style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink)
                            Text("${g.people} ${if (g.people == 1) "person" else "people"} there" + if (g.joined) ", you’re in" else "",
                                style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
                        }
                        Text(if (g.mine || g.joined) "Open" else "Join", color = Shelf.colors.cobalt, style = MaterialTheme.typography.labelLarge)
                    }
                }
                if (d.people.isNotEmpty() && d.parties.none { it.mine }) item {
                    androidx.compose.material3.OutlinedButton(onClick = { scope.launch { runCatching { api.startParty() }.onSuccess(onParty) } },
                        modifier = Modifier.padding(16.dp, 6.dp)) { Text("Start a party", color = Shelf.colors.ink) }
                    Text("Everyone here can join what you’re playing, add songs and vote to skip.", style = MaterialTheme.typography.bodySmall,
                        color = Shelf.colors.ink2, modifier = Modifier.padding(horizontal = 16.dp))
                }
            }
            if (d.people.isEmpty()) item {
                Text("You're the only one on this server. Add people in the admin dashboard, and you can see what they play and make Blends.",
                    style = MaterialTheme.typography.bodyMedium, color = Shelf.colors.ink2, modifier = Modifier.padding(20.dp))
            }
            if (d.activity.isNotEmpty()) item { Heading("Friend activity") }
            items(d.activity, key = { "a${it.user.id}" }) { a ->
                val t = a.now?.track ?: a.last?.track ?: return@items
                Row(Modifier.fillMaxWidth().clickable { onAlbum(t.albumId) }.padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    CaseCover(api.coverUrl(t.albumId, t.cover, 160), t.album, fallbackColor(t.album), Modifier.size(52.dp))
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text(a.user.username, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink,
                            modifier = if (onProfile != null) Modifier.clickable { onProfile(a.user.id) } else Modifier)
                        Text("${t.title}, ${t.artist}", style = MaterialTheme.typography.bodyMedium, color = Shelf.colors.ink2, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        val where = when {
                            a.now?.playing == true -> "Playing now" + (a.now.device?.let { " on $it" } ?: "")
                            a.now != null -> "Paused" + (a.now.device?.let { " on $it" } ?: "")
                            else -> "Last played " + ago(a.last!!.at)
                        }
                        Text(where, style = MaterialTheme.typography.bodySmall, color = if (a.now?.playing == true) Shelf.colors.cobalt else Shelf.colors.ink2)
                    }
                }
            }
            if (d.people.isNotEmpty()) item { Heading(if (onProfile != null) "Everyone here" else "Blend") }
            items(d.people, key = { "p${it.id}" }) { p ->
                // A person opens their profile (with its Blend button); without profiles, the Blend itself.
                Row(Modifier.fillMaxWidth().clickable(enabled = onProfile != null || p.canBlend) { if (onProfile != null) onProfile(p.id) else onBlend(p.id) }
                    .padding(horizontal = 16.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    ArtistAvatar(null, p.username, albumColor(null, p.username), Modifier.size(52.dp))
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text(p.username, style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink)
                        Text(if (p.canBlend) "A playlist of both your tastes" else "Keeps their listening to themselves",
                            style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
                    }
                }
            }
            item { Spacer(Modifier.size(24.dp)) }
        }
    }
}

@Composable
private fun Heading(text: String) = Text(text, style = MaterialTheme.typography.titleLarge, color = Shelf.colors.ink,
    modifier = Modifier.padding(start = 16.dp, top = 18.dp, bottom = 6.dp))

/** "5 minutes ago", "3 hours ago", "2 days ago". */
private fun ago(at: Double, now: Double = System.currentTimeMillis() / 1000.0): String {
    val s = (now - at).coerceAtLeast(0.0)
    return when {
        s < 90 -> "just now"
        s < 3600 -> "${(s / 60).toInt()} minutes ago"
        s < 7200 -> "an hour ago"
        s < 86400 -> "${(s / 3600).toInt()} hours ago"
        s < 172800 -> "yesterday"
        else -> "${(s / 86400).toInt()} days ago"
    }
}
