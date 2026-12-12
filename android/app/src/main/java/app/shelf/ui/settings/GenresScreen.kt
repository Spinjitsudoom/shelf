package app.shelf.ui.settings

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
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
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import app.shelf.R
import app.shelf.data.GenreChoice
import app.shelf.data.GenrePicks
import app.shelf.ui.theme.Shelf
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// Genre picks, as on the web (genres.js; the server's src/shelf/picks.py): tap a genre once for
// More, again for Less, again for neither. Offered once at first sign-in (the broad genres) and
// kept in Settings → Your genres (each broad genre opens to its narrower ones).

const val GENRES_NOTE = "More plays it more in your mixes, Home and Autoplay. Less plays it less; music you choose yourself always plays."

fun nextPick(v: Int): Int = when (v) { 1 -> -1; -1 -> 0; else -> 1 }
fun pickLabel(v: Int): String = when (v) { 1 -> "More"; -1 -> "Less"; else -> "" }

@Composable
private fun GenreChip(g: GenreChoice, pick: Int, onTap: () -> Unit) {
    val more = pick == 1
    val less = pick == -1
    Surface(
        onClick = onTap,
        shape = RoundedCornerShape(50),
        color = if (more) Shelf.colors.cobalt else androidx.compose.ui.graphics.Color.Transparent,
        border = BorderStroke(1.dp, if (more) Shelf.colors.cobalt else Shelf.colors.rule),
        modifier = Modifier.heightIn(min = 40.dp).testTag("genre-${g.genre}")
            .semantics { contentDescription = if (pick != 0) "${g.name}: ${pickLabel(pick)}" else g.name },
    ) {
        Row(Modifier.padding(horizontal = 14.dp, vertical = 9.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            val ink = when { more -> Shelf.colors.cobaltInk; less -> Shelf.colors.ink2; else -> Shelf.colors.ink }
            if (pick != 0) Text(if (more) "+" else "−", color = ink, style = MaterialTheme.typography.labelLarge)
            Text(g.name, color = ink, style = MaterialTheme.typography.labelLarge,
                textDecoration = if (less) TextDecoration.LineThrough else null)
            if (pick != 0) Text(pickLabel(pick), color = ink, style = MaterialTheme.typography.labelSmall)
        }
    }
}

/** The chips; [narrower]: each broad genre opens to its narrower ones. [picks] holds the current picks. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun GenrePicker(data: GenrePicks, picks: MutableMap<String, Int>, narrower: Boolean, onChange: () -> Unit) {
    fun tap(g: GenreChoice) {
        val v = nextPick(picks[g.genre] ?: 0)
        if (v == 0) picks.remove(g.genre) else picks[g.genre] = v
        onChange()
    }
    if (!narrower) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            data.umbrellas.forEach { g -> GenreChip(g, picks[g.genre] ?: 0) { tap(g) } }
        }
        return
    }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        data.umbrellas.forEach { g ->
            var open by remember(g.genre) { mutableStateOf(false) }
            Row(verticalAlignment = Alignment.CenterVertically) {
                GenreChip(g, picks[g.genre] ?: 0) { tap(g) }
                if (g.narrower.isNotEmpty()) IconButton(onClick = { open = !open }, modifier = Modifier.testTag("genre-more-${g.genre}")) {
                    Icon(painterResource(R.drawable.ic_down), if (open) "Fewer kinds of ${g.name}" else "More kinds of ${g.name}",
                        tint = Shelf.colors.ink2, modifier = Modifier.size(20.dp).rotate(if (open) 180f else 0f))
                }
            }
            if (open) FlowRow(Modifier.padding(start = 18.dp, bottom = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp)) {
                g.narrower.forEach { n -> GenreChip(n, picks[n.genre] ?: 0) { tap(n) } }
            }
        }
        if (data.other.isNotEmpty()) {
            Text("Other picks", style = MaterialTheme.typography.titleMedium, color = Shelf.colors.ink, modifier = Modifier.padding(top = 12.dp))
            Text("Genres you picked that aren’t in the library any more.", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                data.other.forEach { o -> GenreChip(o, picks[o.genre] ?: 0) { tap(o) } }
            }
        }
    }
}

/** Settings → Your genres: the picker, saved a moment after each tap. */
@Composable
fun GenresSettings(load: suspend () -> GenrePicks?, save: suspend (Map<String, Int>) -> Unit) {
    var data by remember { mutableStateOf<GenrePicks?>(null) }
    var failed by remember { mutableStateOf(false) }
    var note by remember { mutableStateOf("") }
    val picks = remember { mutableStateMapOf<String, Int>() }
    val scope = rememberCoroutineScope()
    var saving by remember { mutableStateOf<Job?>(null) }
    LaunchedEffect(Unit) {
        val got = runCatching { load() }.getOrNull()
        if (got == null) failed = true else { picks.putAll(got.picks()); data = got }
    }
    Column(Modifier.padding(horizontal = 20.dp, vertical = 8.dp).testTag("genres-settings"), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(GENRES_NOTE, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
        val d = data
        when {
            failed -> Text("Couldn’t load your genres.", style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
            d == null -> {}
            d.umbrellas.isEmpty() && d.other.isEmpty() ->
                Text("Your library doesn’t have genres to pick from yet. They come from the songs’ genre tags.",
                    style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
            else -> {
                GenrePicker(d, picks, narrower = true) {
                    note = ""
                    saving?.cancel()
                    saving = scope.launch {
                        delay(600)
                        note = if (runCatching { save(picks.toMap()) }.isSuccess) "Saved" else "Couldn’t save. Try again."
                    }
                }
                if (note.isNotEmpty()) Text(note, style = MaterialTheme.typography.bodySmall, color = Shelf.colors.ink2)
            }
        }
    }
}

/** First sign-in: "What do you like?" with the broad genres. Done saves; Skip, or closing it,
 * counts as asked. */
@Composable
fun GenresFirstRun(data: GenrePicks, onDone: (Map<String, Int>?) -> Unit) {
    val picks = remember { mutableStateMapOf<String, Int>() }
    AlertDialog(
        onDismissRequest = { onDone(null) },
        containerColor = Shelf.colors.sleeve,
        title = { Text("What do you like?", color = Shelf.colors.ink) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()).testTag("genres-first"), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Tap a genre once for more of it, twice for less. Your mixes, Home and Autoplay lean that way. You can change these any time in Settings.",
                    style = MaterialTheme.typography.bodyMedium, color = Shelf.colors.ink2)
                GenrePicker(data, picks, narrower = false) {}
            }
        },
        confirmButton = {
            Button(onClick = { onDone(picks.toMap()) }, colors = ButtonDefaults.buttonColors(containerColor = Shelf.colors.cobalt,
                contentColor = Shelf.colors.cobaltInk)) { Text("Done") }
        },
        dismissButton = { OutlinedButton(onClick = { onDone(null) }) { Text("Skip", color = Shelf.colors.ink) } },
    )
}
