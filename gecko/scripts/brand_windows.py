"""Give the packaged native Gecko launcher Minefox PE resources.

Only a fresh package copy is changed. All non-resource section bytes and the
entry point are checked against Mozilla's original. The result is an unsigned
Minefox derivative, not a Mozilla-signed executable. DLLs are never edited.
"""
import ctypes
from ctypes import wintypes
import hashlib
import json
from pathlib import Path
import struct


def sha(data): return hashlib.sha256(data).hexdigest()


def pe_layout(data):
    pe = struct.unpack_from('<I', data, 0x3c)[0]
    if data[pe:pe+4] != b'PE\0\0': raise ValueError('Not a PE executable')
    count = struct.unpack_from('<H', data, pe+6)[0]
    size = struct.unpack_from('<H', data, pe+20)[0]
    optional = pe+24
    magic = struct.unpack_from('<H', data, optional)[0]
    directories = optional + (112 if magic == 0x20b else 96)
    entry = struct.unpack_from('<I', data, optional+16)[0]
    sections = {}
    for index in range(count):
        header=optional+size+index*40
        name=data[header:header+8].split(b'\0')[0].decode('ascii')
        virtual_size, _, raw_size, offset=struct.unpack_from('<4I',data,header+8)
        # Resource editor may realign padding; compare actual section contents.
        sections[name]=sha(data[offset:offset+min(raw_size,virtual_size)])
    return {'entry':entry,'sections':sections,'certificate_directory':directories+32}


def align(data): return data + b'\0' * (-len(data) % 4)


def block(key, value=b'', children=(), text=False):
    header=struct.pack('<3H',0,len(value)//2 if text else len(value),int(text))
    content=align(header+(key+'\0').encode('utf-16le'))+value
    for child in children: content=align(content)+child
    return struct.pack('<H',len(content))+content[2:]


def version_resource(version):
    a,b,c=(int(n) for n in version.split('.'))
    fixed=struct.pack('<13I',0xFEEF04BD,0x10000,162<<16,0,(a<<16)|b,c<<16,0x3f,0,0x40004,1,0,0,0)
    fields={'CompanyName':'Minefox contributors','FileDescription':'Minefox Gecko browser',
            'FileVersion':'162.0','InternalName':'MinefoxRuntime','OriginalFilename':'MinefoxRuntime.exe',
            'ProductName':'Minefox','ProductVersion':version,
            'LegalCopyright':'Mozilla contributors; Minefox resource modifications'}
    strings=[block(key,(value+'\0').encode('utf-16le'),text=True) for key,value in fields.items()]
    return block('VS_VERSION_INFO',fixed,[
        block('StringFileInfo',children=[block('040904b0',children=strings)]),
        block('VarFileInfo',children=[block('Translation',struct.pack('<HH',0x409,1200))])])


def resource_names(path, resource_type):
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.LoadLibraryExW.argtypes=[wintypes.LPCWSTR,wintypes.HANDLE,wintypes.DWORD]
    kernel.LoadLibraryExW.restype=wintypes.HMODULE
    kernel.FreeLibrary.argtypes=[wintypes.HMODULE]
    callback_type=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HMODULE,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ssize_t)
    names=[]
    def found(module,kind,name,param):
        names.append(name if name<=65535 else ctypes.wstring_at(name));return True
    callback=callback_type(found)
    kernel.EnumResourceNamesW.argtypes=[wintypes.HMODULE,ctypes.c_void_p,callback_type,ctypes.c_ssize_t]
    handle=kernel.LoadLibraryExW(str(path),None,2)
    if not handle: raise ctypes.WinError(ctypes.get_last_error())
    try: kernel.EnumResourceNamesW(handle,resource_type,callback,0)
    finally: kernel.FreeLibrary(handle)
    return names


def resource_languages(path, kind, name):
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.LoadLibraryExW.argtypes=[wintypes.LPCWSTR,wintypes.HANDLE,wintypes.DWORD]
    kernel.LoadLibraryExW.restype=wintypes.HMODULE
    kernel.FreeLibrary.argtypes=[wintypes.HMODULE]
    callback_type=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HMODULE,ctypes.c_void_p,ctypes.c_void_p,wintypes.WORD,ctypes.c_ssize_t)
    languages=[]
    def found(module,kind,name,language,param): languages.append(language);return True
    callback=callback_type(found)
    kernel.EnumResourceLanguagesW.argtypes=[wintypes.HMODULE,ctypes.c_void_p,ctypes.c_void_p,callback_type,ctypes.c_ssize_t]
    handle=kernel.LoadLibraryExW(str(path),None,2)
    pointer=name if isinstance(name,int) else ctypes.cast(ctypes.c_wchar_p(name),ctypes.c_void_p)
    if not handle: raise ctypes.WinError(ctypes.get_last_error())
    try: kernel.EnumResourceLanguagesW(handle,kind,pointer,callback,0)
    finally: kernel.FreeLibrary(handle)
    return languages


def resource_bytes(path, kind, name, language):
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.LoadLibraryExW.argtypes=[wintypes.LPCWSTR,wintypes.HANDLE,wintypes.DWORD]
    kernel.LoadLibraryExW.restype=wintypes.HMODULE
    kernel.FreeLibrary.argtypes=[wintypes.HMODULE]
    kernel.FindResourceExW.argtypes=[wintypes.HMODULE,ctypes.c_void_p,ctypes.c_void_p,wintypes.WORD]
    kernel.FindResourceExW.restype=wintypes.HANDLE
    kernel.SizeofResource.argtypes=[wintypes.HMODULE,wintypes.HANDLE]
    kernel.LoadResource.argtypes=[wintypes.HMODULE,wintypes.HANDLE]
    kernel.LoadResource.restype=wintypes.HANDLE
    kernel.LockResource.argtypes=[wintypes.HANDLE]
    kernel.LockResource.restype=ctypes.c_void_p
    handle=kernel.LoadLibraryExW(str(path),None,2)
    pointer=name if isinstance(name,int) else ctypes.cast(ctypes.c_wchar_p(name),ctypes.c_void_p)
    if not handle: raise ctypes.WinError(ctypes.get_last_error())
    try:
        resource=kernel.FindResourceExW(handle,kind,pointer,language)
        if not resource:raise ctypes.WinError(ctypes.get_last_error())
        size=kernel.SizeofResource(handle,resource)
        loaded=kernel.LoadResource(handle,resource)
        address=kernel.LockResource(loaded)
        if not address:raise ctypes.WinError(ctypes.get_last_error())
        return ctypes.string_at(address,size)
    finally:kernel.FreeLibrary(handle)


def brand(original, destination, icon, version='0.14.0'):
    original=original.resolve(strict=True);destination=destination.resolve()
    if original==destination: raise ValueError('Never modify the original runtime executable')
    source=original.read_bytes();before=pe_layout(source)
    groups=resource_names(original,14)
    if not groups: raise ValueError('No native application icons were found')
    icons=resource_names(original,3)
    next_id=max((n for n in icons if isinstance(n,int)),default=0)+1
    data=bytearray(source)
    certificate,size=struct.unpack_from('<II',data,before['certificate_directory'])
    struct.pack_into('<II',data,before['certificate_directory'],0,0)
    if certificate and certificate+size==len(data): del data[certificate:]
    destination.write_bytes(data)
    ico=icon.read_bytes()
    reserved,kind,count=struct.unpack_from('<3H',ico)
    if (reserved,kind)!=(0,1) or not 1<=count<=32: raise ValueError('Invalid ICO')
    frames=[];group=bytearray(struct.pack('<3H',0,1,count))
    for index in range(count):
        width,height,colors,unused,planes,bits,length,offset=struct.unpack_from('<4B2H2I',ico,6+index*16)
        content=ico[offset:offset+length]
        if len(content)!=length: raise ValueError('Truncated icon')
        resource_id=next_id+index
        frames.append((resource_id,content))
        group.extend(struct.pack('<4B2HIH',width,height,colors,unused,planes,bits,length,resource_id))
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.BeginUpdateResourceW.argtypes=[wintypes.LPCWSTR,wintypes.BOOL]
    kernel.BeginUpdateResourceW.restype=wintypes.HANDLE
    kernel.UpdateResourceW.argtypes=[wintypes.HANDLE,ctypes.c_void_p,ctypes.c_void_p,wintypes.WORD,ctypes.c_void_p,wintypes.DWORD]
    kernel.EndUpdateResourceW.argtypes=[wintypes.HANDLE,wintypes.BOOL]
    handle=kernel.BeginUpdateResourceW(str(destination),False)
    if not handle: raise ctypes.WinError(ctypes.get_last_error())
    def update(kind,name,content,language=0):
        name_pointer=name if isinstance(name,int) else ctypes.cast(ctypes.c_wchar_p(name),ctypes.c_void_p)
        buffer=ctypes.create_string_buffer(content)
        if not kernel.UpdateResourceW(handle,kind,name_pointer,language,buffer,len(content)):
            raise ctypes.WinError(ctypes.get_last_error())
    try:
        for resource_id,content in frames: update(3,resource_id,content)
        for name in groups:
            for language in resource_languages(original,14,name): update(14,name,bytes(group),language)
        for name in resource_names(original,16):
            for language in resource_languages(original,16,name): update(16,name,version_resource(version),language)
    except BaseException:
        kernel.EndUpdateResourceW(handle,True);raise
    if not kernel.EndUpdateResourceW(handle,False): raise ctypes.WinError(ctypes.get_last_error())
    result=destination.read_bytes();after=pe_layout(result)
    comparable={name:digest for name,digest in before['sections'].items() if name!='.rsrc'}
    if after['entry']!=before['entry'] or any(after['sections'].get(name)!=digest for name,digest in comparable.items()):
        destination.unlink();raise RuntimeError('Native executable code changed; branded output rejected')
    if struct.unpack_from('<II',result,after['certificate_directory'])!=(0,0): raise RuntimeError('Stale Mozilla signature remains')
    for name in groups:
        for language in resource_languages(destination,14,name):
            if resource_bytes(destination,14,name,language)!=bytes(group):raise RuntimeError('An original application icon remains')
    for resource_id,content in frames:
        if resource_bytes(destination,3,resource_id,0)!=content:raise RuntimeError('Icon frame verification failed')
    return {'method':'Windows resource update only','original_sha256':sha(source),'sha256':sha(result),
            'non_resource_sections':comparable,'native_code_unchanged':True,'mozilla_signature_retained':False,
            'icon_groups':groups,'icon_frames':count,'product':'Minefox','version':version}


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path);parser.add_argument('destination',type=Path);parser.add_argument('icon',type=Path)
    args=parser.parse_args();print(json.dumps(brand(args.source,args.destination,args.icon),indent=2))
