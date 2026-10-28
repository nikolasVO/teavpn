package app.teavpn.tv

import app.teavpn.tv.verification.TvChecks
import kotlinx.coroutines.runBlocking
import org.junit.Test

class TvSessionTest {
    @Test fun sessionFlows() = runBlocking { TvChecks.runAll(); Unit }
}
