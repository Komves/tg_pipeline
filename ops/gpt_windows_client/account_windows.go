package main

import (
 "encoding/json"
 "errors"
 "fmt"
 "os"
 "path/filepath"
 "strings"
 "syscall"
 "unsafe"
)

// The public GPT.exe has no account credentials. The customer enters the
// login/password supplied privately by Vesya once. Windows DPAPI protects
// account.dat for this Windows user on this machine.
type dataBlob struct {
 Size uint32
 Data *byte
}
func blob(b []byte) dataBlob {
 if len(b)==0{return dataBlob{}}
 return dataBlob{Size:uint32(len(b)),Data:&b[0]}
}
func crypt(input []byte, decrypt bool)([]byte,error){
 library:=syscall.NewLazyDLL("crypt32.dll")
 function:="CryptProtectData"
 if decrypt{function="CryptUnprotectData"}
 proc:=library.NewProc(function)
 free:=syscall.NewLazyDLL("kernel32.dll").NewProc("LocalFree")
 in:=blob(input)
 entropy:=[]byte("GPT Windows launcher isolated profile v1")
 extra:=blob(entropy)
 out:=dataBlob{}
 success,_,_:=proc.Call(uintptr(unsafe.Pointer(&in)),0,
    uintptr(unsafe.Pointer(&extra)),0,0,0x1,uintptr(unsafe.Pointer(&out)))
 if success==0{return nil,errors.New("Windows не смогла прочитать защищённые настройки")}
 defer free.Call(uintptr(unsafe.Pointer(out.Data)))
 if out.Data==nil||out.Size==0||out.Size>16384{return nil,errors.New("Неверные защищённые настройки")}
 return append([]byte(nil),unsafe.Slice(out.Data,out.Size)...),nil
}
func localDir()(string,error){
 root:=os.Getenv("LOCALAPPDATA")
 if root==""{return "",errors.New("Нет папки LocalAppData")}
 base:=filepath.Join(root,"GPT")
 if err:=os.MkdirAll(base,0700);err!=nil{return "",err}
 return base,nil
}
func accountFile(base string)string{return filepath.Join(base,"account.dat")}
func readAccount(base string)(account,error){
 var a account
 data,err:=os.ReadFile(accountFile(base));if err!=nil{return a,err}
 plaintext,err:=crypt(data,true);if err!=nil{return a,err}
 if err=json.Unmarshal(plaintext,&a);err!=nil{return a,err}
 if !validAccount(a){return a,errors.New("Неверный формат учётной записи")}
 return a,nil
}
func storeAccount(base string,a account)error{
 if !validAccount(a){return errors.New("Неверные параметры учётной записи")}
 plaintext,err:=json.Marshal(a);if err!=nil{return err}
 ciphertext,err:=crypt(plaintext,false);if err!=nil{return err}
 temp:=accountFile(base)+".tmp"
 if err=os.WriteFile(temp,ciphertext,0600);err!=nil{return err}
 if err=os.Rename(temp,accountFile(base));err!=nil{_ = os.Remove(temp);return err}
 return nil
}
type credUIInfo struct {
 Size uint32
 Parent uintptr
 Message *uint16
 Caption *uint16
 Banner uintptr
}
func promptAccount()(account,error){
 var a account
 msg,_:=syscall.UTF16PtrFromString("Введи логин и пароль, которые прислала Веся. Пароль будет защищён средствами Windows.")
 caption,_:=syscall.UTF16PtrFromString("GPT — подключение")
 target,_:=syscall.UTF16PtrFromString("GPT HTTPS Proxy")
 ui:=credUIInfo{Size:uint32(unsafe.Sizeof(credUIInfo{})),Message:msg,Caption:caption}
 var username [513]uint16
 var password [257]uint16
 var save uint32
 const flags=0x40000|0x80|0x2|0x8 // generic, always show, no persistence, no certificates
 status,_,_:=syscall.NewLazyDLL("credui.dll").NewProc("CredUIPromptForCredentialsW").Call(
  uintptr(unsafe.Pointer(&ui)),uintptr(unsafe.Pointer(target)),0,0,
  uintptr(unsafe.Pointer(&username[0])),uintptr(len(username)),
  uintptr(unsafe.Pointer(&password[0])),uintptr(len(password)),
  uintptr(unsafe.Pointer(&save)),uintptr(flags))
 if status==1223{return a,errors.New("Ввод отменён")}
 if status!=0{return a,fmt.Errorf("Ошибка окна ввода Windows (%d)",status)}
 a.Username=strings.TrimSpace(syscall.UTF16ToString(username[:]))
 a.Password=syscall.UTF16ToString(password[:])
 for i:=range password{password[i]=0}
 if !validAccount(a){return a,errors.New("Проверь логин gpt_... и пароль из сообщения Веси")}
 return a,nil
}
func loadAccount()(Config,error){
 c:=Config{Host:upstreamHost,Port:upstreamPort}
 base,err:=localDir();if err!=nil{return c,err}
 // Only an explicit --reset drops a saved credential. Installation does not.
 if len(os.Args)>1 && os.Args[1]=="--reset" {
  if err:=os.Remove(accountFile(base));err!=nil&&!os.IsNotExist(err){return c,err}
 }
 a,err:=readAccount(base)
 if err!=nil{
  a,err=promptAccount();if err!=nil{return c,err}
  if err=verifyAccount(a);err!=nil{return c,err}
  if err=storeAccount(base,a);err!=nil{return c,err}
 }
 c.Username=a.Username
 c.Password=a.Password
 return c,nil
}

// Setup.exe handles installation, shortcuts and uninstall.
// The launcher never copies itself or calls PowerShell.

func notice(message string) {
 title,_:=syscall.UTF16PtrFromString("GPT")
 body,_:=syscall.UTF16PtrFromString(message)
 proc:=syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")
 proc.Call(0,uintptr(unsafe.Pointer(body)),uintptr(unsafe.Pointer(title)),0x10)
}

func openChrome() error {
 candidates:=[]string{
  filepath.Join(os.Getenv("ProgramFiles"),"Google","Chrome","Application","chrome.exe"),
  filepath.Join(os.Getenv("ProgramFiles(x86)"),"Google","Chrome","Application","chrome.exe"),
  filepath.Join(os.Getenv("LOCALAPPDATA"),"Google","Chrome","Application","chrome.exe"),
 }
 profile:=filepath.Join(os.Getenv("LOCALAPPDATA"),"GPT","ChromeProfile")
 return launchChrome(candidates, profile)
}

func runApp(){select{}}
