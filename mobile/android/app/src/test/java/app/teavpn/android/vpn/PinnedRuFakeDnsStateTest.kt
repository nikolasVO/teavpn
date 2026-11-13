package app.teavpn.android.vpn

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.nio.file.Files
import java.nio.file.attribute.PosixFilePermissions

class PinnedRuFakeDnsStateTest {
    @get:Rule val temporary = TemporaryFolder()
    @Test fun provisioningMatchesNativeContractAndNeverRecreatesLostFiles() {
        val directory = File(temporary.root, "allocator")
        PinnedRuFakeDnsState.provision(directory)
        val journal = directory.listFiles()!!.single { it.extension == "journal" }
        val checkpoint = directory.listFiles()!!.single { it.extension == "checkpoint" }
        val header = JSONObject(journal.readText())
        assertEquals(PinnedRuFakeDnsState.CORE_MARKER, header.getString("format"))
        assertEquals("198.18.0.0/15", header.getString("pool"))
        assertEquals(65535, header.getInt("capacity"))
        assertEquals(PinnedRuPolicy.sha256(journal.readBytes()), JSONObject(checkpoint.readText()).getString("sha256"))
        assertEquals(0L, JSONObject(checkpoint.readText()).getLong("records"))
        assertEquals(PosixFilePermissions.fromString("rwx------"), Files.getPosixFilePermissions(directory.toPath()))
        assertEquals(PosixFilePermissions.fromString("rw-------"), Files.getPosixFilePermissions(journal.toPath()))
        assertThrows(java.nio.file.FileAlreadyExistsException::class.java) { PinnedRuFakeDnsState.provision(directory) }
        assertTrue(journal.delete())
        assertThrows(IllegalArgumentException::class.java) { PinnedRuFakeDnsState.requirePresent(directory) }
        assertFalse(journal.exists())
    }
    @Test fun symlinksAndPublicModesAreRefused() {
        val directory = File(temporary.root, "allocator")
        PinnedRuFakeDnsState.provision(directory)
        val link = File(temporary.root, "alias")
        Files.createSymbolicLink(link.toPath(), directory.toPath())
        assertThrows(IllegalArgumentException::class.java) { PinnedRuFakeDnsState.requirePresent(link) }
        Files.setPosixFilePermissions(directory.toPath(), PosixFilePermissions.fromString("rwxr-xr-x"))
        assertThrows(IllegalArgumentException::class.java) { PinnedRuFakeDnsState.requirePresent(directory) }
    }
    @Test fun officialUnpatchedCoreCannotEnterStrictMode() {
        assertThrows(IllegalArgumentException::class.java) { PinnedRuFakeDnsState.requireCompatibleCore("26.10.31") }
        PinnedRuFakeDnsState.requireCompatibleCore("26.10.31-teavpn-persistent-fakedns-v1")
    }
}
