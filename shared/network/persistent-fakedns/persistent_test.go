package fakedns

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/xtls/xray-core/common/net"
)

func provisionTest(t *testing.T, capacity int) (string, *net.IPNet) {
	t.Helper()
	directory := filepath.Join(t.TempDir(), "allocator")
	if err := os.Mkdir(directory, 0700); err != nil {
		t.Fatal(err)
	}
	_, pool, _ := net.ParseCIDR("198.18.0.0/29")
	header, _ := json.Marshal(persistentHeader{Format: PersistentFakeDNSCapability, Pool: pool.String(), Capacity: uint64(capacity)})
	header = append(header, '\n')
	digest := sha256.Sum256(header)
	checkpoint, _ := json.Marshal(persistentCheckpoint{Format: PersistentFakeDNSCapability, Records: 0, SHA256: hex.EncodeToString(digest[:])})
	for suffix, data := range map[string][]byte{"journal": header, "checkpoint": checkpoint} {
		if err := os.WriteFile(filepath.Join(directory, persistentName(pool.String())+"."+suffix), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	return directory, pool
}

func TestPersistentMonotonicRestartAndExhaustion(t *testing.T) {
	directory, pool := provisionTest(t, 2)
	state, err := openPersistentPool(directory, pool, 2)
	if err != nil {
		t.Fatal(err)
	}
	first := state.lookup("A.EXAMPLE.")[0]
	if state.restore(first) != "a.example" {
		t.Fatal("missing provenance")
	}
	state.file.Close()
	state, err = openPersistentPool(directory, pool, 2)
	if err != nil {
		t.Fatal(err)
	}
	defer state.file.Close()
	if state.restore(first) != "" {
		t.Fatal("cached fakeIP was active after restart without DNS")
	}
	second := state.lookup("b.example")[0]
	if first.String() == second.String() {
		t.Fatal("address reassigned")
	}
	if len(state.lookup("c.example")) != 0 {
		t.Fatal("exhausted allocator did not block")
	}
	if stable := state.lookup("a.example")[0]; stable.String() != first.String() {
		t.Fatal("domain lost immutable mapping")
	}
	state.active[first.String()] = time.Now().Add(-time.Second)
	if state.restore(first) != "" {
		t.Fatal("expired fakeIP restored")
	}
	if len(state.lookup("bad..example")) != 0 {
		t.Fatal("invalid name allocated")
	}
}

func TestPersistentStorageDamageCannotResetAllocator(t *testing.T) {
	for _, damage := range []string{"truncate", "missing", "checkpoint", "symlink", "capacity"} {
		t.Run(damage, func(t *testing.T) {
			directory, pool := provisionTest(t, 2)
			state, err := openPersistentPool(directory, pool, 2)
			if err != nil {
				t.Fatal(err)
			}
			state.lookup("a.example")
			state.file.Close()
			journal := filepath.Join(directory, persistentName(pool.String())+".journal")
			checkpoint := filepath.Join(directory, persistentName(pool.String())+".checkpoint")
			size := 2
			switch damage {
			case "truncate":
				info, _ := os.Stat(journal)
				os.Truncate(journal, info.Size()-1)
			case "missing":
				os.Remove(journal)
			case "checkpoint":
				os.WriteFile(checkpoint, []byte("{}\n"), 0600)
			case "symlink":
				os.Rename(journal, journal+".actual")
				os.Symlink(journal+".actual", journal)
			case "capacity":
				size = 3
			}
			if unsafe, err := openPersistentPool(directory, pool, size); err == nil {
				unsafe.file.Close()
				t.Fatal("damaged allocator accepted")
			}
		})
	}
}

func TestPersistentExclusiveLockAndPrivateFiles(t *testing.T) {
	directory, pool := provisionTest(t, 2)
	state, err := openPersistentPool(directory, pool, 2)
	if err != nil {
		t.Fatal(err)
	}
	if unsafe, err := openPersistentPool(directory, pool, 2); err == nil {
		unsafe.file.Close()
		t.Fatal("second process writer accepted")
	}
	state.file.Close()
	journal := filepath.Join(directory, persistentName(pool.String())+".journal")
	os.Chmod(journal, 0644)
	if unsafe, err := openPersistentPool(directory, pool, 2); err == nil {
		unsafe.file.Close()
		t.Fatal("public journal accepted")
	}
}
