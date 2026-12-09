package main

/*
#cgo LDFLAGS: -framework AppKit -framework Security
#include <stdlib.h>
#include <string.h>
#include "native_darwin.h"
*/
import "C"

import (
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"unsafe"
)

func init() {
	// AppKit presentation and the event loop belong to the initial thread.
	runtime.LockOSThread()
}

func loadAccount() (Config, error) {
	config := Config{Host: upstreamHost, Port: upstreamPort}
	saved, err := readMacAccount()
	if err == nil {
		if err = verifyAccount(saved); err == nil {
			config.Username, config.Password = saved.Username, saved.Password
			return config, nil
		}
	}
	if !errors.Is(err, fs.ErrNotExist) && !errors.Is(err, errAccountRejected) {
		return config, err
	}

	credentials, err := promptMacAccount(errors.Is(err, errAccountRejected))
	if err != nil {
		return config, err
	}
	if err := verifyAccount(credentials); err != nil {
		return config, err
	}
	if err := saveMacAccount(credentials); err != nil {
		return config, err
	}
	config.Username, config.Password = credentials.Username, credentials.Password
	return config, nil
}

func readMacAccount() (account, error) {
	var credentials account
	var data unsafe.Pointer
	var size C.size_t
	status := C.gpt_read_credential(&data, &size)
	switch status {
	case C.gpt_keychain_not_found:
		return credentials, fs.ErrNotExist
	case 0:
		defer C.gpt_free_credential(data, size)
	default:
		return credentials, fmt.Errorf("не удалось прочитать данные в Связке ключей (код %d)", status)
	}
	if data == nil || size == 0 || size > 16384 {
		return credentials, errors.New("неверный формат данных в Связке ключей")
	}
	plaintext := C.GoBytes(data, C.int(size))
	defer clear(plaintext)
	if err := json.Unmarshal(plaintext, &credentials); err != nil || !validAccount(credentials) {
		return credentials, errors.New("неверный формат данных в Связке ключей")
	}
	return credentials, nil
}

func saveMacAccount(credentials account) error {
	plaintext, err := json.Marshal(credentials)
	if err != nil {
		return err
	}
	defer clear(plaintext)
	status := C.gpt_write_credential(unsafe.Pointer(&plaintext[0]), C.size_t(len(plaintext)))
	if status != 0 {
		return fmt.Errorf("не удалось сохранить данные в Связке ключей (код %d)", status)
	}
	return nil
}

func promptMacAccount(retry bool) (account, error) {
	var username, password *C.char
	var retryFlag C.int
	if retry {
		retryFlag = 1
	}
	result := C.gpt_prompt_credential(retryFlag, &username, &password)
	if result == 0 {
		return account{}, errPromptCancelled
	}
	if result < 0 {
		return account{}, errors.New("не удалось прочитать данные из окна входа")
	}
	defer C.free(unsafe.Pointer(username))
	defer C.gpt_free_credential(unsafe.Pointer(password), C.strlen(password))
	credentials := account{Username: strings.TrimSpace(C.GoString(username)), Password: C.GoString(password)}
	if !validAccount(credentials) {
		return account{}, errors.New("проверь логин gpt_... и пароль из сообщения Веси")
	}
	return credentials, nil
}

func notice(message string) {
	value := C.CString(message)
	defer C.free(unsafe.Pointer(value))
	C.gpt_notice(value)
}

func openChrome() error {
	home, err := os.UserHomeDir()
	if err != nil {
		return err
	}
	base, err := os.UserConfigDir()
	if err != nil {
		return err
	}
	chrome := "Google Chrome.app/Contents/MacOS/Google Chrome"
	return launchChrome([]string{
		filepath.Join("/Applications", chrome),
		filepath.Join(home, "Applications", chrome),
	}, filepath.Join(base, "Vesya", "GPT", "ChromeProfile"))
}

func runApp() {
	C.gpt_run_app()
}

//export gpt_reopen_chrome
func gpt_reopen_chrome() {
	if err := openChrome(); err != nil {
		notice(err.Error())
	}
}
