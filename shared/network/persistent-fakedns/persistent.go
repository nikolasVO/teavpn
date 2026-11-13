// TeaVPN persistent FakeDNS extension. Copyright 2026 TeaVPN authors.
// SPDX-License-Identifier: MPL-2.0
package fakedns

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"math/big"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/xtls/xray-core/common/net"
	"golang.org/x/net/idna"
)

const PersistentFakeDNSCapability = "teavpn-persistent-fakedns-v1"
const persistentLease = 600 * time.Second

// The immutable journal never reassigns an address. A separate durable checkpoint
// detects truncation, partial writes and damaged records. Both files MUST be
// explicitly provisioned before enrollment; this package never creates them.
// A crash between the journal fsync and checkpoint fsync deliberately blocks
// reopening rather than accepting uncertain storage. Restore both from the same
// verified backup; never delete or reinitialize an enrolled allocator.
type persistentPool struct {
	file       *os.File
	checkpoint string
	pool       *net.IPNet
	capacity   uint64
	count      uint64
	chain      string
	domains    map[string]net.Address
	reverse    map[string]string
	active     map[string]time.Time
	failed     bool
}

type persistentHeader struct {
	Format   string `json:"format"`
	Pool     string `json:"pool"`
	Capacity uint64 `json:"capacity"`
}

type persistentRecord struct {
	Sequence uint64 `json:"sequence"`
	Domain   string `json:"domain"`
	Previous string `json:"previous"`
}

type persistentCheckpoint struct {
	Format  string `json:"format"`
	Records uint64 `json:"records"`
	SHA256  string `json:"sha256"`
}

func persistentName(pool string) string {
	digest := sha256.Sum256([]byte(pool))
	return hex.EncodeToString(digest[:16])
}

func strictJSON(data []byte, target any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return err
	}
	if err := decoder.Decode(new(any)); err != io.EOF {
		return fmt.Errorf("trailing JSON")
	}
	return nil
}

func managedDomain(domain string) (string, error) {
	name, err := idna.Lookup.ToASCII(strings.TrimSuffix(strings.ToLower(domain), "."))
	if err != nil || name == "" || len(name) > 253 {
		return "", fmt.Errorf("invalid domain")
	}
	for _, label := range strings.Split(name, ".") {
		if label == "" || len(label) > 63 || label[0] == '-' || label[len(label)-1] == '-' {
			return "", fmt.Errorf("invalid domain")
		}
		for _, c := range label {
			if !((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-') {
				return "", fmt.Errorf("invalid domain")
			}
		}
	}
	return name, nil
}

func openPersistentPool(directory string, pool *net.IPNet, size int) (*persistentPool, error) {
	if !filepath.IsAbs(directory) {
		return nil, fmt.Errorf("persistent FakeDNS directory must be absolute")
	}
	info, err := os.Lstat(directory)
	if err != nil || !info.IsDir() || info.Mode().Perm() != 0700 {
		return nil, fmt.Errorf("persistent FakeDNS directory is missing or not private")
	}
	name := filepath.Join(directory, persistentName(pool.String()))
	file, err := openPrivateLocked(name + ".journal")
	if err != nil {
		return nil, fmt.Errorf("persistent FakeDNS journal: %w", err)
	}
	ok := false
	defer func() {
		if !ok {
			file.Close()
		}
	}()
	checkpointFile, err := openPrivateRead(name + ".checkpoint")
	if err != nil {
		return nil, fmt.Errorf("persistent FakeDNS checkpoint: %w", err)
	}
	checkpointData, err := io.ReadAll(io.LimitReader(checkpointFile, 4097))
	checkpointFile.Close()
	if err != nil || len(checkpointData) > 4096 {
		return nil, fmt.Errorf("invalid checkpoint")
	}
	var checkpoint persistentCheckpoint
	if err = strictJSON(checkpointData, &checkpoint); err != nil || checkpoint.Format != PersistentFakeDNSCapability {
		return nil, fmt.Errorf("invalid checkpoint")
	}
	reader := bufio.NewReader(file)
	headerBytes, err := reader.ReadBytes('\n')
	if err != nil || len(headerBytes) > 4096 {
		return nil, fmt.Errorf("missing allocator header")
	}
	var header persistentHeader
	if err = strictJSON(headerBytes, &header); err != nil || header.Format != PersistentFakeDNSCapability || header.Pool != pool.String() || header.Capacity != uint64(size) {
		return nil, fmt.Errorf("allocator header does not match configuration")
	}
	ones, bits := pool.Mask.Size()
	if size < 1 || (bits-ones < 63 && uint64(size) > ((uint64(1)<<uint(bits-ones))-2)) {
		return nil, fmt.Errorf("invalid persistent capacity")
	}
	hash := sha256.Sum256(headerBytes)
	state := &persistentPool{file: file, checkpoint: name + ".checkpoint", pool: pool, capacity: uint64(size), chain: hex.EncodeToString(hash[:]), domains: map[string]net.Address{}, reverse: map[string]string{}, active: map[string]time.Time{}}
	for {
		line, readErr := reader.ReadBytes('\n')
		if readErr == io.EOF && len(line) == 0 {
			break
		}
		if readErr != nil || len(line) > 4096 {
			return nil, fmt.Errorf("damaged allocator record")
		}
		var record persistentRecord
		if err = strictJSON(line, &record); err != nil || record.Sequence != state.count+1 || record.Sequence > state.capacity || record.Previous != state.chain {
			return nil, fmt.Errorf("damaged allocator sequence")
		}
		domain, domainErr := managedDomain(record.Domain)
		if domainErr != nil || domain != record.Domain {
			return nil, fmt.Errorf("invalid allocator domain")
		}
		if _, exists := state.domains[domain]; exists {
			return nil, fmt.Errorf("duplicate allocator domain")
		}
		address := state.address(record.Sequence)
		state.domains[domain] = address
		state.reverse[address.String()] = domain
		state.count++
		hash = sha256.Sum256(line)
		state.chain = hex.EncodeToString(hash[:])
	}
	if state.count != checkpoint.Records || state.chain != checkpoint.SHA256 {
		return nil, fmt.Errorf("allocator checkpoint mismatch; recovery required")
	}
	if _, err = file.Seek(0, io.SeekEnd); err != nil {
		return nil, err
	}
	ok = true
	return state, nil
}

func (p *persistentPool) address(sequence uint64) net.Address {
	number := new(big.Int).SetBytes(p.pool.IP)
	number.Add(number, new(big.Int).SetUint64(sequence))
	length := 16
	if p.pool.IP.To4() != nil {
		length = 4
	}
	return net.IPAddress(number.FillBytes(make([]byte, length)))
}

// Called under Holder.mu. A fresh process intentionally starts with no active
// leases, so a cached stale FakeIP cannot route until this process observes DNS.
func (p *persistentPool) lookup(domain string) []net.Address {
	if p.failed {
		return nil
	}
	domain, err := managedDomain(domain)
	if err != nil {
		return nil
	}
	address, exists := p.domains[domain]
	if !exists {
		if p.count >= p.capacity {
			return nil
		}
		record := persistentRecord{Sequence: p.count + 1, Domain: domain, Previous: p.chain}
		line, err := json.Marshal(record)
		if err != nil {
			return nil
		}
		line = append(line, '\n')
		if _, err = p.file.Write(line); err != nil {
			p.failed = true
			return nil
		}
		if err = p.file.Sync(); err != nil {
			p.failed = true
			return nil
		}
		digest := sha256.Sum256(line)
		chain := hex.EncodeToString(digest[:])
		checkpoint := persistentCheckpoint{Format: PersistentFakeDNSCapability, Records: record.Sequence, SHA256: chain}
		data, _ := json.Marshal(checkpoint)
		data = append(data, '\n')
		temporary, err := os.CreateTemp(filepath.Dir(p.checkpoint), ".checkpoint-")
		if err != nil {
			p.failed = true
			return nil
		}
		tmpName := temporary.Name()
		defer os.Remove(tmpName)
		if _, err = temporary.Write(data); err == nil {
			err = temporary.Sync()
		}
		closeErr := temporary.Close()
		if err == nil {
			err = closeErr
		}
		if err == nil {
			err = os.Rename(tmpName, p.checkpoint)
		}
		if err == nil {
			var directory *os.File
			directory, err = os.Open(filepath.Dir(p.checkpoint))
			if err == nil {
				err = directory.Sync()
				directory.Close()
			}
		}
		if err != nil {
			p.failed = true
			return nil
		}
		address = p.address(record.Sequence)
		p.count = record.Sequence
		p.chain = chain
		p.domains[domain] = address
		p.reverse[address.String()] = domain
	}
	p.active[address.String()] = time.Now().Add(persistentLease)
	return []net.Address{address}
}

func (p *persistentPool) restore(address net.Address) string {
	if p.failed {
		return ""
	}
	expires, active := p.active[address.String()]
	now := time.Now()
	if !active || now.After(expires) || now.Before(expires.Add(-persistentLease)) {
		return ""
	}
	return p.reverse[address.String()]
}
