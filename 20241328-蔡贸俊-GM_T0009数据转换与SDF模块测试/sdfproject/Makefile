CC      := gcc
CFLAGS  := -std=c11 -Wall -Wextra -Wpedantic -Werror -Iinclude
LDFLAGS := -ldl
TARGET  := bin/testsdf
SRCS    := src/testsdf.c src/utils.c

.PHONY: all test clean

all: $(TARGET)

$(TARGET): $(SRCS) include/utils.h
	@mkdir -p bin
	$(CC) $(CFLAGS) $(SRCS) -o $(TARGET) $(LDFLAGS)

test: $(TARGET)
	./$(TARGET)

clean:
	rm -f $(TARGET)
