target_compile_options(hlime PRIVATE -include "${CMAKE_CURRENT_LIST_DIR}/dictionary.h")
# The SDK's exported CMake targets hardcode /Library. Use the unpacked SDK
# directly so a build never needs to modify the installed input method.
foreach(component Core Config Utils)
    target_include_directories(hlime SYSTEM PRIVATE "${SDK}/include/Fcitx5/${component}")
    target_link_libraries(hlime PRIVATE "${SDK}/lib/libFcitx5${component}.dylib")
endforeach()
set_target_properties(hlime PROPERTIES SUFFIX ".so" SKIP_BUILD_RPATH YES)
target_link_options(hlime PRIVATE "LINKER:-rpath,/Library/Input Methods/Fcitx5.app/Contents/lib")
foreach(target hl_core hlime)
    target_compile_options(${target} PRIVATE "-ffile-prefix-map=${HL_SOURCE}=.")
endforeach()
