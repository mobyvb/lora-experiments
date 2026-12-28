#include "build/sketch.cpp"
int pins[32]; Port Serial; E EEPROM; int ledG=255, ledR=1;
// argv[1] = pty path for the link; stdin lines "down <pin>" / "up <pin>" / "leds".
int main(int argc,char**argv){
  for(int&p:pins)p=HIGH;
  Serial.fd=open(argv[1],O_RDWR|O_NOCTTY|O_NONBLOCK);
  fcntl(0,F_SETFL,O_NONBLOCK);
  setup(); std::string cmd; char b[64];
  for(;;){ ssize_t n=::read(0,b,sizeof b); if(n==0) return 0;
    if(n>0){ cmd.append(b,n); size_t i; while((i=cmd.find('\n'))!=std::string::npos){ std::string l=cmd.substr(0,i); cmd.erase(0,i+1);
      int pin; if(sscanf(l.c_str(),"down %d",&pin)==1) pins[pin]=LOW; else if(sscanf(l.c_str(),"up %d",&pin)==1) pins[pin]=HIGH;
      else if(l=="leds"){ fprintf(stderr,"LEDS green=%d red=%s\n",255-ledG,ledR==LOW?"on":"off"); } } }
    loop(); usleep(500); }
}
