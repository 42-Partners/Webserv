#include "Handlers/ErrorHandler.hpp"
#include "HttpResponse/ErrorPage.hpp"
#include "Logger/Logger.hpp"

#include <fstream>
#include <sstream>

static bool loadErrorPage( const std::string & path, std::string & page );
static std::string errorPageBody( const ServerConfig & config, int errorCode );
static std::string resolveErrorPagePath( const ServerConfig & config, const std::string & errorUri );

HttpResponse handleError( const ServerConfig & config, int error ) {
	HttpResponse response;

	response.setStatus( error );
	response.setBody( errorPageBody( config, error ) );

	if ( error >= 500 )
		response.setKeepAlive( false );

	response.setHeader( "Content-Type", "text/html; charset=utf-8" );

	std::ostringstream ss;
	ss << response.getStatusCode();
	Logger::error("Error Handler", "HTTP error -> " + ss.str());

	return response;
}

static bool loadErrorPage( const std::string & path, std::string & page ) {
	std::ifstream file( path.c_str() );

	if ( !file.is_open() )
		return false;
	
	std::ostringstream buffer;
	buffer << file.rdbuf();

	if ( file.bad() || buffer.fail() )
		return false;
	
	page = buffer.str();
	return true;
}

static std::string errorPageBody( const ServerConfig & config, int errorCode ) {
	const std::map<int, std::string> & errorPages = config.getErrorPages();
	std::map<int, std::string>::const_iterator it = errorPages.find( errorCode );

	if ( it != errorPages.end() ) {
		std::string fullPath = resolveErrorPagePath( config, it->second );
		std::string page;
		if ( loadErrorPage( fullPath, page ) )
			return page;
	}

	return defaultErrorPage( errorCode );
}

static std::string resolveErrorPagePath( const ServerConfig & config, const std::string & errorUri ) {
	const LocationConfig * loc = config.resolveLocation( errorUri );
	if ( !loc )
		return "";

	std::string root = loc->getRoot();

	if ( root.empty() ) return "";

	if ( root[root.size() - 1] == '/' && errorUri[0] == '/' )
		return root + errorUri.substr( 1 );

	return root + errorUri;
}
