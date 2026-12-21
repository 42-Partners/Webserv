*This project has been created as part of the 42 curriculum by \<armeneze>, \<gustaoli>, \<rafaoliv>.*

# Webserv

## Description

**Webserv** is a custom, non-blocking HTTP/1.1 web server written in **C++98** from scratch, inspired by Nginx. The goal of this project is to gain a deep, practical understanding of the HTTP protocol, socket programming, I/O multiplexing, and server architecture without relying on external networking libraries.

### Key Features
- **Single-process, non-blocking I/O:** Uses `poll()` to handle multiple simultaneous client connections efficiently without blocking.
- **HTTP/1.1 Compliance:** Supports core methods including `GET`, `POST`, and `DELETE`, along with proper status codes and response headers.
- **Configuration File Parsing:** Reads an Nginx-inspired configuration file to define multiple servers, host/port bindings, server names, default error pages, client max body sizes, and route-specific rules (`location` blocks).
- **Static & Dynamic Content:** Serves static files, supports directory listing (`autoindex`), handles HTTP redirections, and supports file uploads.
- **CGI Support:** Executes dynamic scripts (e.g., Python, PHP) via Common Gateway Interface (CGI) with appropriate environment variables and timeout handling.

## Instructions

### Prerequisites
- A Unix-like operating system (Linux or macOS)
- A C++ compiler supporting the C++98 standard (`c++`, `g++`, or `clang++`)
- `make`
- Optional: `python3` or `php-cgi` for testing CGI endpoints, and `curl` / a web browser for testing requests.

### Compilation
Clone the repository and compile the project using the provided `Makefile`:

```bash
git clone https://github.com/42-Partners/Webserv.git
cd Webserv
make
```

Additional Makefile rules:
- `make clean` — Removes object files.
- `make fclean` — Removes object files and the compiled `webserv` executable.
- `make re` — Recompiles the project from scratch.

### Execution
Run the server by passing a valid configuration file as an argument (if omitted, it will attempt to load a default configuration file if supported):

```bash
./webserv [path/to/configuration_file.conf]
```

**Example:**
```bash
./webserv config/default.conf
```

### Testing & Usage Examples
Once the server is running (e.g., listening on `http://localhost:8080`), you can test it with a browser or `curl`:

```bash
# Simple GET request
curl -i http://localhost:8080/

# POST request (e.g., uploading a file or form data)
curl -i -X POST -d "name=42&project=webserv" http://localhost:8080/upload

# DELETE request
curl -i -X DELETE http://localhost:8080/upload/example.txt
```

## Project Structure


```text
.
├── Makefile
├── config/          # Server configuration files
├── includes/        # Header files (.hpp)
├── srcs/            # Source files (.cpp)
└── www/             # Default root directory, static pages, and CGI scripts
```

## Resources

### Classic References
- [RFC 9110 — HTTP Semantics](https://datatracker.ietf.org/doc/html/rfc9110) & [RFC 9112 — HTTP/1.1](https://datatracker.ietf.org/doc/html/rfc9112)
- [Beej's Guide to Network Programming](https://beej.us/guide/bgnet/) — Classic reference for POSIX sockets, `bind()`, `listen()`, `accept()`, and non-blocking I/O.
- [MDN Web Docs — HTTP Overview](https://developer.mozilla.org/en-US/docs/Web/HTTP) — Reference for HTTP methods, headers, MIME types, and status codes.
- [Nginx Official Documentation](https://nginx.org/en/docs/) — Reference for configuration file syntax and server behavior.
- [RFC 3875 — The Common Gateway Interface (CGI) Version 1.1](https://datatracker.ietf.org/doc/html/rfc3875)

### AI Usage
AI tools were used during this project for the following tasks:
- *Debugging & Review*
- *Design Clarification:* CGI, Integration, Workflow etc.
- *Documentation:* Structuring and drafting this `README.md` file to adhere to the 42 curriculum requirements.