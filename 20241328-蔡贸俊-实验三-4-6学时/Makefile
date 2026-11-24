CC = gcc
GMSSL_PREFIX ?= /usr/local
GMSSL_LIBDIR ?= $(GMSSL_PREFIX)/lib
CPPFLAGS += -Iinclude -I$(GMSSL_PREFIX)/include
CFLAGS += -std=c11 -O2 -Wall -Wextra -Wpedantic -Werror
LDFLAGS += -L$(GMSSL_LIBDIR) -Wl,-rpath,$(GMSSL_LIBDIR)
LDLIBS += -lgmssl

SOURCES = $(wildcard src/*.c)
HEADERS = $(wildcard include/*.h)
.PHONY: all check rust-check clean
all: build/lab-test build/liblab.a

build/lab-test: tests/test_lab.c $(SOURCES) $(HEADERS)
	mkdir -p build
	$(CC) $(CPPFLAGS) $(CFLAGS) $(LDFLAGS) -o $@ tests/test_lab.c $(SOURCES) $(LDLIBS)

build/liblab.a: $(SOURCES) $(HEADERS)
	mkdir -p build
	$(CC) $(CPPFLAGS) $(CFLAGS) -c src/session.c -o build/session.o
	$(CC) $(CPPFLAGS) $(CFLAGS) -c src/sm2.c -o build/sm2.o
	$(CC) $(CPPFLAGS) $(CFLAGS) -c src/sm2_keys.c -o build/sm2_keys.o
	$(CC) $(CPPFLAGS) $(CFLAGS) -c src/sm3.c -o build/sm3.o
	$(CC) $(CPPFLAGS) $(CFLAGS) -c src/sm4.c -o build/sm4.o
	$(CC) $(CPPFLAGS) $(CFLAGS) -c src/sm4_keys.c -o build/sm4_keys.o
	ar rcs $@ build/*.o

check: build/lab-test
	./build/lab-test

rust-check: build/liblab.a
	cd rust && cargo run --bin verify_rust

clean:
	$(RM) -r build
