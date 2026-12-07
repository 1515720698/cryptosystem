CC      := gcc
CFLAGS  := -std=c11 -Wall -Wextra -Wpedantic -Werror -Iinclude -I/usr/local/include
LDFLAGS := -L/usr/local/lib -Wl,-rpath,/usr/local/lib -lgmssl

.PHONY: all test dual clean

all: bin/test bin/dual_key_hash

bin/test: test/main.c src/sdf.c include/sdf.h
	@mkdir -p bin
	$(CC) $(CFLAGS) test/main.c src/sdf.c -o bin/test $(LDFLAGS)

bin/dual_key_hash: test/dual_key_hash.c src/sdf.c include/sdf.h
	@mkdir -p bin
	$(CC) $(CFLAGS) test/dual_key_hash.c src/sdf.c -o bin/dual_key_hash $(LDFLAGS) -ldl

test: bin/test
	./bin/test

dual: bin/dual_key_hash
	./bin/dual_key_hash

clean:
	rm -f bin/test bin/dual_key_hash
