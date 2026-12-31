#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <cctype>
#include <string>
#include <strings.h>
#include <unistd.h>
#include <fcntl.h>
#include <time.h>
#define PROGMEM
#define PSTR(s) (s)
#define F(s) ((const __FlashStringHelper*)(s))
struct __FlashStringHelper; typedef const char* PGM_P;
#define strcpy_P strcpy
#define memcpy_P memcpy
#define strcasecmp_P strcasecmp
#define snprintf_P snprintf
#define isDigit(c) isdigit((unsigned char)(c))
#define isAlphaNumeric(c) isalnum((unsigned char)(c))
#define LOW 0
#define HIGH 1
#define INPUT_PULLUP 2
#define OUTPUT 1
#define digitalPinHasPWM(p) ((p)==3||(p)==5||(p)==6||(p)==9||(p)==10||(p)==11)
extern int pins[32];
inline uint32_t millis(){ timespec t; clock_gettime(CLOCK_MONOTONIC,&t); return (uint32_t)(t.tv_sec*1000+t.tv_nsec/1000000); }
inline int digitalRead(int p){return pins[p];}
extern int ledG, ledR;
inline void digitalWrite(int p,int v){ if(p==7) ledR=v; } inline void analogWrite(int p,int v){ if(p==13) ledG=v; } inline void pinMode(int,int){}
struct Port { int fd=-1; std::string in;
  void begin(long){}
  void pump(){ char b[256]; ssize_t n; while((n=::read(fd,b,sizeof b))>0) in.append(b,n); }
  int available(){ pump(); return in.size(); }
  int read(){ pump(); char c=in[0]; in.erase(0,1); return c; }
  void out(const char*s){ ::write(fd,s,strlen(s)); }
  void print(const char*s){out(s);} void print(const __FlashStringHelper*s){out((const char*)s);}
  void println(const char*s){out(s); out("\r\n");} void write(char c){ ::write(fd,&c,1);} void write(uint8_t c){ ::write(fd,&c,1);}
};
extern Port Serial;
