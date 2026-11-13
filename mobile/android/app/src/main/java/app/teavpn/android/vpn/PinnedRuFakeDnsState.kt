package app.teavpn.android.vpn

import java.io.File
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.nio.file.Files
import java.nio.file.LinkOption.NOFOLLOW_LINKS
import java.nio.file.StandardOpenOption.CREATE_NEW
import java.nio.file.StandardOpenOption.READ
import java.nio.file.StandardOpenOption.WRITE
import java.nio.file.attribute.PosixFilePermissions
import java.security.MessageDigest

/** Exact provisioning contract of shared/network/persistent-fakedns/init_state.py.
 * Allocation and integrity verification belong to the patched native core.
 * This helper never repairs or recreates an existing allocator.
 */
internal object PinnedRuFakeDnsState {
    const val CAPABILITY = "persistent-fakedns-v1"
    const val CORE_MARKER = "teavpn-persistent-fakedns-v1"
    const val DIRECTORY_NAME = "pinned-ru-fakedns-v1"
    const val POOL = "198.18.0.0/15"
    const val CAPACITY = 65535
    private val directoryMode = PosixFilePermissions.fromString("rwx------")
    private val fileMode = PosixFilePermissions.fromString("rw-------")
    private fun sha256(value: ByteArray) = MessageDigest.getInstance("SHA-256").digest(value)
        .joinToString("") { "%02x".format(it.toInt() and 255) }
    private val basename = sha256(POOL.toByteArray(Charsets.US_ASCII)).take(32)

    fun requireCompatibleCore(version: String) {
        require(version.contains(CORE_MARKER)) { "pinned_core_upgrade_required" }
    }

    fun provision(directory: File) {
        require(directory.isAbsolute) { "pinned_allocator_path_invalid" }
        val path = directory.toPath()
        Files.createDirectory(path, PosixFilePermissions.asFileAttribute(directoryMode))
        val header = "{\"format\":\"$CORE_MARKER\",\"pool\":\"$POOL\",\"capacity\":$CAPACITY}\n"
            .toByteArray(Charsets.US_ASCII)
        val checkpoint = "{\"format\":\"$CORE_MARKER\",\"records\":0,\"sha256\":\"${sha256(header)}\"}\n"
            .toByteArray(Charsets.US_ASCII)
        for ((suffix, bytes) in listOf("journal" to header, "checkpoint" to checkpoint)) {
            FileChannel.open(path.resolve("$basename.$suffix"), setOf(CREATE_NEW, WRITE),
                PosixFilePermissions.asFileAttribute(fileMode)).use { channel ->
                val buffer = ByteBuffer.wrap(bytes)
                while (buffer.hasRemaining()) channel.write(buffer)
                channel.force(true)
            }
        }
        for (parent in listOf(path, path.parent)) {
            FileChannel.open(parent, READ).use { it.force(true) }
        }
        requirePresent(directory)
    }

    fun requirePresent(directory: File) {
        val path = directory.toPath()
        require(directory.isAbsolute && Files.isDirectory(path, NOFOLLOW_LINKS) &&
            Files.getPosixFilePermissions(path, NOFOLLOW_LINKS) == directoryMode) { "pinned_allocator_unavailable" }
        for (suffix in listOf("journal", "checkpoint")) {
            val file = path.resolve("$basename.$suffix")
            require(Files.isRegularFile(file, NOFOLLOW_LINKS) &&
                Files.getPosixFilePermissions(file, NOFOLLOW_LINKS) == fileMode && Files.size(file) > 0) {
                "pinned_allocator_unavailable"
            }
        }
    }
}
