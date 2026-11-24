<?php

// ---------- PYTHON ----------
// Windows (XAMPP): 'python' or a full path, e.g. 'C:\\Python312\\python.exe'
// Linux / Mac: 'python3'
define('PYTHON_BIN', stripos(PHP_OS, 'WIN') === 0 ? 'python' : 'python3');

// ---------- GENETIC ALGORITHM ----------
// Set either value to 0 to use the default thesis parameters.
define('GA_POPULATION', 60);
define('GA_GENERATIONS', 60);

// ---------- UPLOAD ----------
define('MAX_UPLOAD_MB', 10);
