package app.shelf.ui.settings

import app.shelf.data.ShelfApi
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.int
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Before
import org.junit.Test

class GenresTest {
    private val server = MockWebServer()
    private lateinit var api: ShelfApi

    @Before fun setUp() {
        server.start(java.net.InetAddress.getByName("127.0.0.1"), 0)
        api = ShelfApi(server.url("/"), { "t" }, OkHttpClient())
    }

    @After fun tearDown() = server.close()

    private fun json(body: String) =
        server.enqueue(MockResponse.Builder().code(200).addHeader("Content-Type", "application/json").body(body).build())

    private val sample = """{"umbrellas":[{"genre":"metal","name":"Metal","songs":31,"pick":1,
        "narrower":[{"genre":"thrash metal","name":"Thrash Metal","songs":6,"pick":-1}]}],
        "other":[{"genre":"polka","name":"Polka","pick":-1}],"asked":false}"""

    @Test fun aChipCyclesNeitherMoreLess() {
        assertEquals(1, nextPick(0))
        assertEquals(-1, nextPick(1))
        assertEquals(0, nextPick(-1))
        assertEquals("More", pickLabel(1))
        assertEquals("Less", pickLabel(-1))
        assertEquals("", pickLabel(0))
    }

    @Test fun readsThePicker() = runTest {
        json(sample)
        val g = api.genres()
        assertEquals("Metal", g.umbrellas[0].name)
        assertEquals(1, g.umbrellas[0].pick)
        assertEquals(-1, g.umbrellas[0].narrower[0].pick)
        assertEquals("polka", g.other[0].genre)
        assertFalse(g.asked)
        assertEquals(mapOf("metal" to 1, "thrash metal" to -1, "polka" to -1), g.picks())
    }

    @Test fun savesEveryPickAtOnce() = runTest {
        json(sample)
        api.saveGenres(mapOf("metal" to 1, "country" to -1))
        val r = server.takeRequest()
        assertEquals("PUT", r.method)
        assertEquals("/api/me/genres", r.url.encodedPath)
        val picks = Json.parseToJsonElement(r.body!!.utf8()).jsonObject["picks"]!!.jsonObject
        assertEquals(1, picks["metal"]!!.jsonPrimitive.int)
        assertEquals(-1, picks["country"]!!.jsonPrimitive.int)
    }

    @Test fun anOlderServerNeverAsks() {
        val u = Json { ignoreUnknownKeys = true }.decodeFromString(app.shelf.data.User.serializer(), """{"id":1,"username":"a"}""")
        assertEquals(true, u.genresAsked)
    }
}
