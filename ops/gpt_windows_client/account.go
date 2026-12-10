package main

import (
 "bufio"
 "crypto/tls"
 "encoding/base64"
 "errors"
 "fmt"
 "io"
 "net"
 "net/http"
 "strconv"
 "strings"
 "time"
)

const upstreamHost = "ru.paruslegal.ru"
const upstreamPort = 4454

var errAccountRejected = errors.New("Логин или пароль не принят либо доступ отключён. Сверь данные с сообщением Веси")
var errPromptCancelled = errors.New("Ввод отменён")

type account struct {
 Username string `json:"username"`
 Password string `json:"password"`
}

func validAccount(a account)bool{
 if len(a.Username)!=20||!strings.HasPrefix(a.Username,"gpt_"){return false}
 for _,r:=range a.Username[4:]{
  if !strings.ContainsRune("0123456789abcdef",r){return false}
 }
 return len(a.Password)>=16&&len(a.Password)<=256&&!strings.ContainsAny(a.Password,"\r\n")
}

func verifyAccount(a account)error{
 dialer:=&net.Dialer{Timeout:8*time.Second}
 connection,err:=tls.DialWithDialer(dialer,"tcp",net.JoinHostPort(upstreamHost, strconv.Itoa(upstreamPort)),
  &tls.Config{ServerName:upstreamHost,MinVersion:tls.VersionTLS12})
 if err!=nil{return errors.New("Сервер GPT не отвечает")}
 defer connection.Close()
 _=connection.SetDeadline(time.Now().Add(12*time.Second))
 authorization:=base64.StdEncoding.EncodeToString([]byte(a.Username+":"+a.Password))
 request:=fmt.Sprintf("CONNECT chatgpt.com:443 HTTP/1.1\r\nHost: chatgpt.com:443\r\nProxy-Authorization: Basic %s\r\n\r\n",authorization)
 if _,err=io.WriteString(connection,request);err!=nil{return errors.New("Нет связи с прокси GPT")}
 response,err:=http.ReadResponse(bufio.NewReader(connection),&http.Request{Method:http.MethodConnect})
 if err!=nil{return errors.New("Нет ответа от прокси GPT")}
 defer response.Body.Close()
 switch response.StatusCode{
 case 200:return nil
 case 407:return errAccountRejected
 default:return fmt.Errorf("Прокси GPT не разрешил подключение (HTTP %d)",response.StatusCode)
 }
}
