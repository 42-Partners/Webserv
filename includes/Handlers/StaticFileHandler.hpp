#ifndef STATICFILEHANDLER_HPP
#define STATICFILEHANDLER_HPP

#include "config/LocationConfig.hpp"
#include "config/ServerConfig.hpp"
#include "HttpResponse/HttpResponse.hpp"
#include "HttpRequest/HttpRequest.hpp"


std::string resolveFilePath( const LocationConfig & loc, const std::string & requestPath );
HttpResponse handleGet(const HttpRequest & request, const ServerConfig & config, const LocationConfig & loc);
HttpResponse handleDelete(const HttpRequest & request, const ServerConfig & config, const LocationConfig & loc);

#endif