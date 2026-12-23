import sys

import pymysql
import pymysql.charset
import pymysql.constants
import pymysql.converters
import pymysql.cursors
import pymysql.err
import pymysql.protocol
import pymysql.times

sys.modules['MySQLdb'] = pymysql
sys.modules['MySQLdb.charset'] = pymysql.charset
sys.modules['MySQLdb.constants'] = pymysql.constants
sys.modules['MySQLdb.converters'] = pymysql.converters
sys.modules['MySQLdb.cursors'] = pymysql.cursors
sys.modules['MySQLdb.err'] = pymysql.err
sys.modules['MySQLdb.protocol'] = pymysql.protocol
sys.modules['MySQLdb.times'] = pymysql.times

__version__ = '1.2.0'
