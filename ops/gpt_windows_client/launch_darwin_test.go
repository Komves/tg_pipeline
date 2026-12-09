package main

import (
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"
)

func TestLaunchChromeOpensBothTabsInTheProxyProfile(t *testing.T) {
	dir := t.TempDir()
	chrome := filepath.Join(dir, "Google Chrome")
	profile := filepath.Join(dir, "Chrome Profile")
	spy := `#!/bin/sh
printf '%s\n' "$@" > "$0.args.tmp" && mv "$0.args.tmp" "$0.args"
`
	if err := os.WriteFile(chrome, []byte(spy), 0700); err != nil {
		t.Fatal(err)
	}
	if err := launchChrome([]string{chrome}, profile); err != nil {
		t.Fatal(err)
	}
	deadline := time.Now().Add(5 * time.Second)
	for {
		data, err := os.ReadFile(chrome + ".args")
		if err == nil {
			args := strings.Split(strings.TrimSpace(string(data)), "\n")
			if !slices.Contains(args, "--user-data-dir="+profile) || !slices.Contains(args, "--proxy-server=http://"+localAddr) {
				t.Fatalf("Chrome launched without its dedicated proxy profile: %q", args)
			}
			want := []string{"https://chatgpt.com/", "https://web.telegram.org/k/"}
			if len(args) < len(want) || !slices.Equal(args[len(args)-len(want):], want) {
				t.Fatalf("Chrome startup URLs in %q, want %q", args, want)
			}
			return
		}
		if !errors.Is(err, fs.ErrNotExist) || time.Now().After(deadline) {
			t.Fatal(err)
		}
		time.Sleep(10 * time.Millisecond)
	}
}
