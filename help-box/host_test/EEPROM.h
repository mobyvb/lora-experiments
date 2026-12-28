#pragma once
struct E { uint8_t m[8]={0xFF,0xFF,0xFF,0xFF,0xFF,0xFF,0xFF,0xFF}; uint8_t read(int a){return m[a];} void update(int a,uint8_t v){m[a]=v;} };
extern E EEPROM;
