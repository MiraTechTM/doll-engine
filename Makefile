# Doll engine core. No Qt.
#   make
#   make test

CC      ?= gcc
CXX     ?= g++
CFLAGS  ?= -std=c11 -Wall -Wextra -Wno-unused-parameter -O2
CXXFLAGS ?= -std=c++17 -Wall -Wextra -Wno-unused-parameter -O2
CPPFLAGS += -Iinclude -Isrc/core
LDFLAGS += -pthread -lm

SRC := src/core/engine.c src/core/doll.c src/core/sound.c src/core/text.c src/core/world.c src/core/pack.c src/core/skeleton.c
OBJ := $(patsubst src/core/%.c,build/%.o,$(SRC))

.PHONY: all test clean

all: build/libdoll_engine.a

build/libdoll_engine.a: $(OBJ)
	ar rcs $@ $(OBJ)

build/%.o: src/core/%.c include/doll_engine.h src/core/engine_internal.h
	@mkdir -p build
	$(CC) $(CFLAGS) $(CPPFLAGS) -c $< -o $@

build/test_%: tests/test_%.c build/libdoll_engine.a
	$(CC) $(CFLAGS) $(CPPFLAGS) $< -o $@ build/libdoll_engine.a $(LDFLAGS)

build/test_cpp: tests/test_cpp.cpp build/libdoll_engine.a include/doll/engine.hpp
	$(CXX) $(CXXFLAGS) $(CPPFLAGS) $< -o $@ build/libdoll_engine.a $(LDFLAGS)

test: build/test_doll build/test_scene build/test_cpp
	./build/test_doll
	./build/test_scene $(CURDIR)/../doll-assets/packs/mira
	./build/test_cpp

clean:
	rm -rf build
