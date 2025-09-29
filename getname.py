#!/usr/bin/python3
from sys import argv

projectfile = "/opt/gns3/projects/76e694fb-05c7-46c9-acae-d0360855b06b/Lab1.gns3"

def gethash(namelist):
    hashlist = {}
    labfile = []
    with open(projectfile, 'r') as f:
        labfile = f.readlines()
    for name in namelist:
        current_name = ''
        for line in labfile:
            if '"name":' in line and name in line: 
                current_name = line.split('"')[3] if line.split('"')[3] == name else ''
            if '"node_id": ' in line and current_name:
                hashlist[current_name] = line.split('\"')[3]
                current_name = ''
    return hashlist
def getname(hashlist):
    namelist = {}
    labfile = []
    with open(projectfile, 'r') as f:
        labfile = f.readlines()
    for if_id in hashlist:
        for line in labfile:
            if '"name":' in line: 
                name = line.split('"')[3]
            if '"node_id": ' in line and if_id in line:
                if "Lab1" not in name:
                    namelist[name] = line.split('\"')[3]
    return namelist

if __name__ == "__main__":
    if "gethash" in argv[0]:
        if len(argv) == 1:
            print("Usage: gethash [device name ...]")
        namelist = gethash(argv[1:])
        for k in namelist.keys():
            print(f"{k}: {namelist[k]}")
    elif "getname" in argv[0]:
        if len(argv) == 1:
            print("""Usage: getname [device-hash-substring ... ]
            Prints the corresponding device name and full hash to any valid device hash substring for Lab1""")
        namelist = getname(argv[1:])
        for k in namelist.keys():
            print(f"{k}: {namelist[k]}")
    else:
        print("Filename not recognised, name this script either gethash or getname.")
