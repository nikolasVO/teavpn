//go:build unix

package fakedns

import (
	"fmt"
	"golang.org/x/sys/unix"
	"os"
)

func openPrivateRead(path string) (*os.File, error) {
	return openPrivate(path, false)
}
func openPrivateLocked(path string) (*os.File, error) { return openPrivate(path, true) }
func openPrivate(path string, locked bool) (*os.File, error) {
	flags := unix.O_RDONLY | unix.O_NOFOLLOW | unix.O_CLOEXEC
	if locked {
		flags = unix.O_RDWR | unix.O_APPEND | unix.O_NOFOLLOW | unix.O_CLOEXEC
	}
	fd, err := unix.Open(path, flags, 0)
	if err != nil {
		return nil, err
	}
	file := os.NewFile(uintptr(fd), path)
	var stat unix.Stat_t
	if err = unix.Fstat(fd, &stat); err != nil {
		file.Close()
		return nil, err
	}
	if stat.Mode&unix.S_IFMT != unix.S_IFREG || stat.Mode&0777 != 0600 || int(stat.Uid) != os.Getuid() {
		file.Close()
		return nil, fmt.Errorf("allocator file ownership or permissions invalid")
	}
	if locked {
		if err = unix.Flock(fd, unix.LOCK_EX|unix.LOCK_NB); err != nil {
			file.Close()
			return nil, err
		}
	}
	return file, nil
}
