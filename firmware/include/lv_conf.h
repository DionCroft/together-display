#ifndef LV_CONF_H
#define LV_CONF_H
#define LV_COLOR_DEPTH 16
#define LV_COLOR_16_SWAP 0
#define LV_MEM_SIZE (72U * 1024U)
#ifdef TOGETHER_GUITION_4848S040
#define LV_MEM_POOL_INCLUDE "board_lvgl_memory.h"
#define LV_MEM_POOL_ALLOC together_lvgl_pool
#endif
#define LV_FONT_MONTSERRAT_18 1
#define LV_FONT_MONTSERRAT_20 1
#define LV_FONT_MONTSERRAT_22 1
#define LV_FONT_MONTSERRAT_28 1
#define LV_FONT_DEFAULT &lv_font_montserrat_18
#define LV_USE_LOG 0
#define LV_USE_QRCODE 1
#define LV_USE_SJPG 1
#endif
