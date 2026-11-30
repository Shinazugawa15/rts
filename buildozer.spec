[app]
title = Kingdom Wars
package.name = kingdomwars
package.domain = org.kingdomwars
source.dir = .
source.include_exts = py,png,jpg,wav,ogg,ttf,json
source.include_patterns = assets/*,data/*,saves/*,src/*
version = 1.0.0
requirements = python3,pygame
orientation = all
fullscreen = 1
android.permissions = WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE,VIBRATE
android.api = 33
android.minapi = 21
android.archs = arm64-v8a,armeabi-v7a
android.allow_backup = True
android.wakelock = True

[buildozer]
log_level = 2
warn_on_root = 1
