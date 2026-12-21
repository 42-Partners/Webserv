#include "config/LocationConfig.hpp"

LocationConfig::LocationConfig()
    : _path(""),
      _allowedMethods(),
      _root(""),
      _autoindex(false),
      _index("index.html"),
      _cgiExtension(""),
      _cgiPath(""),
      _uploadPath(""),
      _redirect(0, ""),
      _hasMaxBodySize(false),
      _maxBodySize(0) {
      _allowedMethods.push_back("GET");
}

LocationConfig::LocationConfig(const LocationConfig& other)
    : _path(other._path),
      _allowedMethods(other._allowedMethods),
      _root(other._root),
      _autoindex(other._autoindex),
      _index(other._index),
      _cgiExtension(other._cgiExtension),
      _cgiPath(other._cgiPath),
      _uploadPath(other._uploadPath),
      _redirect(other._redirect),
      _hasMaxBodySize(other._hasMaxBodySize),
      _maxBodySize(other._maxBodySize) {
}

LocationConfig& LocationConfig::operator=(const LocationConfig& other) {
    if (this != &other) {
        this->_path = other._path;
        this->_allowedMethods = other._allowedMethods;
        this->_root = other._root;
        this->_autoindex = other._autoindex;
        this->_index = other._index;
        this->_cgiExtension = other._cgiExtension;
        this->_cgiPath = other._cgiPath;
        this->_uploadPath = other._uploadPath;
        this->_redirect = other._redirect;
        this->_hasMaxBodySize = other._hasMaxBodySize;
        this->_maxBodySize = other._maxBodySize;
    }
    return *this;
}

LocationConfig::~LocationConfig() {
}

// Getters
const std::string& LocationConfig::getPath() const { return this->_path; }
const std::vector<std::string>& LocationConfig::getAllowedMethods() const { return this->_allowedMethods; }
std::string LocationConfig::getAllowedMethodsString() const {
    std::string allowedMethods;

    for ( size_t i = 0; i < _allowedMethods.size(); i++ ) {
        if ( i > 0 )
            allowedMethods += ", ";
        allowedMethods += _allowedMethods[i];
    }

    return allowedMethods;
}
const std::string& LocationConfig::getRoot() const { return this->_root; }
bool LocationConfig::getAutoindex() const { return this->_autoindex; }
const std::string& LocationConfig::getIndex() const { return this->_index; }
const std::string& LocationConfig::getCgiExtension() const { return this->_cgiExtension; }
const std::string& LocationConfig::getCgiPath() const { return this->_cgiPath; }
const std::string& LocationConfig::getUploadPath() const { return this->_uploadPath; }
const std::pair<int, std::string>& LocationConfig::getRedirect() const { return this->_redirect; }
bool LocationConfig::hasMaxBodySize() const { return _hasMaxBodySize; }
size_t LocationConfig::getMaxBodySize() const { return _maxBodySize; }

// Setters
void LocationConfig::setPath(const std::string& path) { this->_path = path; }
void LocationConfig::setAllowedMethods(const std::vector<std::string>& methods) { this->_allowedMethods = methods; }
void LocationConfig::setRoot(const std::string& root) { this->_root = root; }
void LocationConfig::setAutoindex(bool autoindex) { this->_autoindex = autoindex; }
void LocationConfig::setIndex(const std::string& index) { this->_index = index; }
void LocationConfig::setCgiExtension(const std::string& ext) { this->_cgiExtension = ext; }
void LocationConfig::setCgiPath(const std::string& path) { this->_cgiPath = path; }
void LocationConfig::setUploadPath(const std::string& path) { this->_uploadPath = path; }
void LocationConfig::setRedirect(const std::pair<int, std::string>& redirect) { this->_redirect = redirect; }
void LocationConfig::setRedirect(int code, const std::string& url) { this->_redirect = std::make_pair(code, url); }
void LocationConfig::setMaxBodySize(size_t size) { _maxBodySize = size; _hasMaxBodySize = true; }

void LocationConfig::addAllowedMethod(const std::string& method) {
    this->_allowedMethods.push_back(method);
}

bool LocationConfig::isMethodAllowed(const std::string& method) const {
    for (size_t i = 0; i < this->_allowedMethods.size(); i++) {
        if (this->_allowedMethods[i] == method) return true;
    }
    return false;
}

bool LocationConfig::hasRedirect() const {
    return !_redirect.second.empty();
}
// root nao pode ser vazio
std::string LocationConfig::resolveFilePath( const std::string & requestPath ) const {
	if (_root.empty())
        return "";
    
    const std::string leftover = requestPath.substr( _path.size() );

	if ( leftover.empty() )
		return _root;

	bool rootEndsWithSlash = _root[_root.size() - 1] == '/';
	bool leftoverStartsWithSlash = leftover[0] == '/';

	std::string filePath;
	if ( !rootEndsWithSlash && !leftoverStartsWithSlash )
		filePath = _root + "/" + leftover;
	else if ( rootEndsWithSlash && leftoverStartsWithSlash )
		filePath = _root + leftover.substr( 1 );
	else 
		filePath = _root + leftover;

	return filePath;
}
