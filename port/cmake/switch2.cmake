# Autorun's horizon-wine/cmake/switch-devkitA64.cmake for Switch 2: libounce in
# libnx's place, the Switch 2 portlibs before the Switch 1 ones.
set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR aarch64)
if(NOT DEFINED ENV{DEVKITPRO})
    message(FATAL_ERROR "Set DEVKITPRO: libounce's specs file reads it too")
endif()
set(DEVKITPRO "$ENV{DEVKITPRO}")
set(DEVKITA64 "${DEVKITPRO}/devkitA64")
set(LIBNX "${DEVKITPRO}/libounce")
set(PORTLIBS2 "${DEVKITPRO}/portlibs/switch2")
set(PORTLIBS "${DEVKITPRO}/portlibs/switch")

foreach(lang C ASM)
    set(CMAKE_${lang}_COMPILER "${DEVKITA64}/bin/aarch64-none-elf-gcc")
endforeach()
set(CMAKE_CXX_COMPILER "${DEVKITA64}/bin/aarch64-none-elf-g++")
set(CMAKE_AR "${DEVKITA64}/bin/aarch64-none-elf-ar")
set(CMAKE_RANLIB "${DEVKITA64}/bin/aarch64-none-elf-ranlib")
set(CMAKE_STRIP "${DEVKITA64}/bin/aarch64-none-elf-strip")

set(CMAKE_FIND_ROOT_PATH "${DEVKITA64}" "${DEVKITPRO}" "${LIBNX}" "${PORTLIBS2}" "${PORTLIBS}")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
foreach(mode LIBRARY INCLUDE PACKAGE)
    set(CMAKE_FIND_ROOT_PATH_MODE_${mode} ONLY)
endforeach()

# x18 is Wine's TEB register, as on Switch 1.
set(flags "-mcpu=cortex-a78c+crypto -mtp=soft -ftls-model=local-exec -fPIE -ffixed-x18")
string(APPEND flags " -ffunction-sections -fdata-sections -D__SWITCH__ -D__SWITCH2__ -DYARG_NX2 -DSWITCH=1 -DNX -D_GNU_SOURCE")
string(APPEND flags " -isystem ${LIBNX}/include -isystem ${PORTLIBS2}/include -isystem ${PORTLIBS}/include")
foreach(lang C CXX ASM)
    set(CMAKE_${lang}_FLAGS_INIT "${flags}")
endforeach()
set(CMAKE_EXE_LINKER_FLAGS_INIT "-specs=${LIBNX}/switch.specs -L${LIBNX}/lib -L${PORTLIBS2}/lib -L${PORTLIBS}/lib -Wl,--gc-sections")

set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
set(CMAKE_CROSSCOMPILING TRUE)
