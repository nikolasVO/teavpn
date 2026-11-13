//go:build !unix

package fakedns

import (
	"fmt"
	"os"
)

func openPrivateRead(string) (*os.File, error) {
	return nil, fmt.Errorf("persistent FakeDNS requires Unix file locking")
}
func openPrivateLocked(string) (*os.File, error) {
	return nil, fmt.Errorf("persistent FakeDNS requires Unix file locking")
}
