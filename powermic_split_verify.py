"""Host-compile the patched C descriptor and report-routing functions."""
from pathlib import Path
import re, sys, tempfile, subprocess, ast

root=Path(sys.argv[1])
init=(root/"shared-module/usb_hid/__init__.c").read_text()
dev=(root/"shared-module/usb_hid/Device.c").read_text()
def function(s,name):
    m=re.search(r"^(?:static )?(?:bool|size_t|uint8_t|uint16_t|void|uint8_t const \*)\s*"+name+r"\(",s,re.M)
    if not m:raise AssertionError("Missing function "+name)
    start=m.start();brace=s.index("{",m.end());depth=1;i=brace+1
    while depth:
        if s[i]=="{":depth+=1
        elif s[i]=="}":depth-=1
        i+=1
    return s[start:i]
def array(s,name):
    m=re.search(r"(?:static )?const uint8_t "+name+r"\[\]\s*=\s*\{",s)
    if not m:raise AssertionError(name)
    return s[m.start():s.index("};",m.end())+2]

# Fixed report copied from the v5 PowerMic-only boot file.
pm=[0x05,0x01,0x09,0x00,0xA1,0x01,0x05,0x08,0x09,0x4B,0x15,0x00,
0x25,0x01,0x95,0x08,0x75,0x01,0x91,0x02,0x05,0x09,0x15,0x00,
0x25,0x01,0x75,0x01,0x95,0x08,0x81,0x01,0x19,0x01,0x29,0x0E,
0x15,0x00,0x25,0x01,0x95,0x0E,0x81,0x02,0x95,0x02,0x81,0x01,
0x05,0xFF,0x09,0x00,0x15,0x00,0x26,0xFF,0x00,0x75,0x08,0x95,
0x27,0xB1,0x00,0xC0]
template=init[init.index("static const uint8_t usb_hid_descriptor_template"):init.index("};")+2]
kbsource=(root/"shared-module/usb_hid/report_descriptors.c").read_text()
kb=array(kbsource,"keyboard_report_descriptor")
struct=(root/"shared-module/usb_hid/Device.h").read_text()
struct=struct[struct.index("typedef struct"):struct.index("} usb_hid_device_obj_t;")+len("} usb_hid_device_obj_t;")]
prefix=r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
typedef intptr_t mp_int_t;
typedef void *mp_obj_t;
typedef uintptr_t mp_obj_base_t;
#define CIRCUITPY_USB_HID_MAX_REPORT_IDS_PER_DESCRIPTOR 4
#define MAX_HID_DEVICES 8
#define USB_HID_EP_NUM_IN 0
#define USB_HID_EP_NUM_OUT 0
#define HID_PROTOCOL_BOOT 0
#define HID_USAGE_PAGE_DESKTOP 1
#define HID_USAGE_DESKTOP_KEYBOARD 6
#define HID_USAGE_DESKTOP_MOUSE 2
#define HID_REPORT_TYPE_INPUT 1
#define HID_REPORT_TYPE_OUTPUT 2
#define HID_REPORT_TYPE_FEATURE 3
#define MP_QSTR_devices 0
#define MP_QSTR_report 0
#define MP_ERROR_TEXT(x) x
#define MP_OBJ_SMALL_INT_VALUE(x) ((mp_int_t)(x))
#define MP_OBJ_NEW_SMALL_INT(x) ((void *)(intptr_t)(x))
#define MP_OBJ_TO_PTR(x) (x)
#define MP_OBJ_SENTINEL NULL
#define RUN_BACKGROUND_TASKS ((void)0)
typedef int hid_report_type_t;
static int mp_type_OSError;
static uint64_t ticks;
static int last_instance,last_id,last_len;
static uint8_t last_payload[64];
static int background_copies;
static int interface_names;
static bool ready[2]={true,true};
typedef struct {uint8_t current_interface,current_endpoint,num_in_endpoints,num_out_endpoints;} descriptor_counts_t;
static void mp_arg_validate_length_max(size_t n,size_t m,int q){(void)q;assert(n<=m);}
static void mp_arg_validate_length(size_t n,size_t m,int q){(void)q;assert(n==m);}
static void mp_raise_msg(int *t,const char *s){(void)t;fprintf(stderr,"%s\n",s);abort();}
static void *gc_alloc(size_t n,bool ignored){(void)ignored;return calloc(1,n);}
static void *port_malloc(size_t n,bool ignored){(void)ignored;return malloc(n);}
static uint64_t supervisor_ticks_ms64(void){return ++ticks;}
static bool tud_connected(void){return false;}
static bool tud_suspended(void){return false;}
static void tud_remote_wakeup(void){}
static bool tud_hid_n_ready(uint8_t instance){assert(instance<2);return ready[instance];}
static uint8_t tud_hid_n_get_protocol(uint8_t instance){(void)instance;return 1;}
static bool tud_hid_n_report(uint8_t instance,uint8_t id,void *data,uint16_t len){
 last_instance=instance;last_id=id;last_len=len;memcpy(last_payload,data,len);return true;
}
static void usb_add_interface_name(uint8_t index,const char *name,const char *suffix){
 (void)index;(void)suffix;assert(strcmp(name,interface_names==0?"PowerMicII-NS":"Bridge Keyboard")==0);interface_names++;
}
"""
globals=r"""
static uint8_t *hid_report_descriptor;
static usb_hid_device_obj_t hid_devices[MAX_HID_DEVICES];
static mp_int_t num_hid_devices;
static uint8_t hid_boot_device;
static bool hid_boot_device_requested;
static bool hid_split_powermic;
static char *custom_usb_hid_interface_name="PowerMicII-NS";
typedef struct {mp_int_t length;usb_hid_device_obj_t *items[8];} fake_tuple;
static mp_int_t mp_obj_len(mp_obj_t o){return ((fake_tuple*)o)->length;}
static mp_obj_t mp_obj_subscr(mp_obj_t o,mp_obj_t i,mp_obj_t s){(void)s;return ((fake_tuple*)o)->items[(intptr_t)i];}
static void usb_hid_set_devices_from_hid_devices(void){background_copies++;}
"""
names=["usb_hid_enabled","usb_hid_boot_device","usb_hid_descriptor_length","usb_hid_add_single_descriptor","usb_hid_add_descriptor","common_hal_usb_hid_enable","usb_hid_report_descriptor_length","usb_hid_build_report_descriptor","usb_hid_get_device_with_report_id_on_interface","tud_hid_descriptor_report_cb","tud_hid_set_protocol_cb"]
functions="\n".join(function(init,n) for n in names)
functions+="\n"+"\n".join(function(dev,n) for n in ["get_report_id_idx","usb_hid_device_create_report_buffers","common_hal_usb_hid_device_send_report","tud_hid_get_report_cb","tud_hid_set_report_cb"])
main=r"""
int main(void){
 usb_hid_device_obj_t pm={.report_descriptor=pm_bytes,.report_descriptor_length=sizeof(pm_bytes),.usage_page=1,.usage=0,.num_report_ids=1,.report_ids={0},.in_report_lengths={3},.out_report_lengths={1}};
 usb_hid_device_obj_t keyboard={.report_descriptor=keyboard_report_descriptor,.report_descriptor_length=sizeof(keyboard_report_descriptor),.usage_page=1,.usage=6,.num_report_ids=1,.report_ids={1},.in_report_lengths={8},.out_report_lengths={1}};
 fake_tuple pair={.length=2,.items={&pm,&keyboard}};
 assert(common_hal_usb_hid_enable(&pair,0));assert(hid_split_powermic);
 assert(hid_devices[0].hid_interface==0&&hid_devices[1].hid_interface==1);
 assert(usb_hid_descriptor_length()==64);
 uint8_t config[64]={0};uint8_t string_index=6;
 descriptor_counts_t counts={.current_interface=3,.current_endpoint=4,.num_in_endpoints=4,.num_out_endpoints=3};
 assert(usb_hid_add_descriptor(config,&counts,&string_index,usb_hid_report_descriptor_length(),0)==64);
 assert(counts.current_interface==5&&counts.current_endpoint==6);
 assert(config[2]==3&&config[34]==4);
 assert(config[HID_IN_ENDPOINT_INDEX]==0x84&&config[32+HID_IN_ENDPOINT_INDEX]==0x85);
 assert(config[HID_OUT_ENDPOINT_INDEX]==4&&config[32+HID_OUT_ENDPOINT_INDEX]==5);
 assert(config[16]==sizeof(pm_bytes)&&config[48]==sizeof(keyboard_report_descriptor));
 assert(interface_names==2);
 usb_hid_build_report_descriptor();
 assert(memcmp(tud_hid_descriptor_report_cb(0),pm_bytes,sizeof(pm_bytes))==0);
 assert(memcmp(tud_hid_descriptor_report_cb(1),keyboard_report_descriptor,sizeof(keyboard_report_descriptor))==0);
 assert(tud_hid_descriptor_report_cb(2)==NULL);
 for(int i=0;i<2;i++)usb_hid_device_create_report_buffers(&hid_devices[i]);
 uint8_t dictate[3]={0,4,0};
 common_hal_usb_hid_device_send_report(&hid_devices[0],dictate,3,0);
 assert(last_instance==0&&last_id==0&&last_len==3&&memcmp(last_payload,dictate,3)==0);
 uint8_t letter[8]={0,0,15,0,0,0,0,0};
 common_hal_usb_hid_device_send_report(&hid_devices[1],letter,8,1);
 assert(last_instance==1&&last_id==1&&last_len==8&&memcmp(last_payload,letter,8)==0);
 uint8_t buffer[64]={0};
 assert(tud_hid_get_report_cb(0,0,HID_REPORT_TYPE_INPUT,buffer,39)==3);
 assert(memcmp(buffer,dictate,3)==0);
 assert(tud_hid_get_report_cb(1,1,HID_REPORT_TYPE_INPUT,buffer,64)==8);
 assert(memcmp(buffer,letter,8)==0);
 assert(tud_hid_get_report_cb(1,0,HID_REPORT_TYPE_INPUT,buffer,3)==0);
 uint8_t pm_led=1;uint8_t keyboard_leds[2]={1,2};
 tud_hid_set_report_cb(0,0,HID_REPORT_TYPE_OUTPUT,&pm_led,1);
 tud_hid_set_report_cb(1,0,HID_REPORT_TYPE_OUTPUT,keyboard_leds,2);
 assert(hid_devices[0].out_report_buffers[0][0]==1);
 assert(hid_devices[1].out_report_buffers[0][0]==2);
 tud_hid_set_report_cb(1,0,HID_REPORT_TYPE_OUTPUT,NULL,0);
 uint8_t wrong[2]={2,99};tud_hid_set_report_cb(1,0,HID_REPORT_TYPE_OUTPUT,wrong,2);
 assert(hid_devices[0].out_report_buffers[0][0]==1&&hid_devices[1].out_report_buffers[0][0]==2);
 tud_hid_set_protocol_cb(1,0);assert(!hid_boot_device_requested);
 fake_tuple single={.length=1,.items={&pm}};
 assert(common_hal_usb_hid_enable(&single,0));assert(!hid_split_powermic);
 assert(usb_hid_descriptor_length()==32&&hid_devices[0].hid_interface==0);
 assert(background_copies==2);
 puts("Separate HID C verification passed: original PowerMic descriptor, interfaces, endpoints, independent report routing and control transfers.");
 return 0;
}
"""
source=prefix+struct+template+globals+"\nconst uint8_t pm_bytes[]={"+",".join(map(str,pm))+"};\n"+kb+"\n"+functions+"\n"+main
with tempfile.TemporaryDirectory() as td:
 c=Path(td)/"verify.c";exe=Path(td)/"verify";c.write_text(source)
 subprocess.run(["gcc","-std=c11","-Wall","-Wextra","-Werror","-fsanitize=address,undefined","-g",str(c),"-o",str(exe)],check=True)
 # Deliberately retained firmware buffers are not process-lifetime leaks.
 import os
 env=dict(os.environ,ASAN_OPTIONS="detect_leaks=0")
 subprocess.run([str(exe)],check=True,env=env)
