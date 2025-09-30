#!/usr/bin/python3
from sys import argv
from os import getenv
from getname import getname, gethash
import requests
from telnetlib import Telnet
from time import sleep
from pprint import pprint
import threading

debug = False
addressingfile = argv[1]
if addressingfile[-4:] != ".csv":
    print(f"Addressing plan {addressingfile} not a csv file, aborting")
    print(addressingfile[:-4])
    exit(1)

# Addressingplan dict lookup constants
PUBLIC_SUBNET = "public-ip"
PRIVATE_SUBNET = "private-ip"
AS = "as"
DEVICE_COUNT = "device-count"
COST = "cost"

try:
    project_id = getenv('GNS3_PROJECT_ID')
except:
    print("GNS3_PROJECT_ID must be set to the id of the project you want to configure.")
    exit(1)
rest_api_url = f"http://localhost:3080/v2/projects/{project_id}/nodes"
addressingplan = dict()
ignorewords = ["As1","As2","As3","As4","As5","As6","As7","As8", "Public IP", "Private IP", "P2P link subnet", "Device", "*"] # Used to filter between per-device configuration and per-interface configuration


def configure_node(node, addressingplan):
    device = node["name"]
    if debug:
        print(f"Configuring device {device} at port {node['console']}")

    # If node isn't working, make an attempt to fix it.
    if node["console_type"] == "telnet":
        while True:
            if node["status"] != "started":
                print(f"Node {device} {node['status']}")
                requests.post(f"{rest_api_url}/{node['node_id']}/start", timeout = 1)
                sleep(15) # Just gotta hope this is enough
                continue
            try: 
                with Telnet('localhost', node["console"]) as tn:
                    tn.write(b'')
            except Exception as e:
                requests.post(f"{rest_api_url}/{node['node_id']}/stop", timeout = 1)
                print(f"Failed to access {device}")
                return 1
            break
            
        # Check if machine is using vyos or not
        # If machine isn't using vyos it is using frr
        if 'vyos' in node['properties'].get("cdrom_image",''):
            return configure_vyos(node,addressingplan)
        else:
            return configure_frr(node,addressingplan)
    else: raise Exception(f"node {device} does not have a telnet console.")

def configure_vyos(node, addressingplan):
    with Telnet('localhost', node["console"]) as tn:
        device = node["name"]
        login_prompt = b'Password: '
        prompt = "vyos@vyos:~$ ".encode('ascii')
        configure_prompt = "vyos@vyos# ".encode('ascii')
        skiplist = []

        # Initiate connection and log in
        tn.write(b'vyos\n')
        response = tn.read_until(login_prompt, timeout=1)
        if login_prompt not in response:
            print(response)
            print(f'{device} timed out.')
            return (1, device)
        tn.write(b'vyos\n')
        tn.read_until(prompt, timeout=5)

        # Prepare to configure interfaces
        tn.write(b'configure\n')
        tn.read_until(configure_prompt, timeout=1)

        # Delete old configs
        tn.write(b'delete interfaces\n')
        tn.read_until(configure_prompt, timeout=5)
        tn.write(b'commit\n')
        tn.read_until(configure_prompt, timeout=5)

        for interface in addressingplan[device].keys():
            # Send configuration message
            cidr = addressingplan[device][interface]

            if interface == 'lo':
                interfacetype = 'loopback'
            else:
                interfacetype = 'ethernet'

            tn.write(f'set interfaces {interfacetype} {interface} address \'{cidr}\'\n'.encode('ascii'))
            tn.read_until(configure_prompt, timeout=5)

        # Save changes and log out
        tn.write(b'commit\n')
        tn.read_until(configure_prompt, timeout=5)
        tn.write(b'save\n')
        tn.read_until(configure_prompt, timeout=5)
        tn.write(b'show interfaces\n')
        tn.read_until(configure_prompt, timeout=5)
        tn.write(b'exit\n')
        tn.read_until(prompt, timeout=5)
        tn.write(b'logout\n')
        tn.read_until(b'vyos login: ')
    return (1, device)

def nextLine(string):
    for line in string.split(b'\r\n'):
        yield line.decode()

def configure_frr(node, addressingplan):
    with Telnet('localhost', node["console"]) as tn:
        device = node["name"]
        prompt = f"{device}# ".encode('ascii')
        conf_prompt = f"{device}(config)# ".encode('ascii')
        if_conf_prompt = f"{device}(config-if)# ".encode('ascii')
        ospf_prompt = f"{device}(config-router)# ".encode('ascii')
        skiplist = []

        # Initiate connection
        tn.write(b"end\n")
        response = tn.read_until(prompt, timeout=1)
        if prompt not in response:
            # Something went wrong...
            print(f'{device} timed out.')
            return (1, device)

        # Get previous config
        tn.write(b"sh run\n")
        previous_config = tn.read_until(prompt)
        interface_config = dict()
        frr_version = None
        bgp_config = dict()
        prefix_list = list()
        current_config = None

        print("Line generator reached")
        line = 'init'
        line_reader = nextLine(previous_config)
        while line != 'end':
            line = next(line_reader)
            print(line)
            if 'frr version' in line and frr_version == None:
                # Example line: frr version 8.4_git
                frr_version = line.split()[2]

        print("Line generator finished")
            
        return
        # Please just accept that this works
        # interface_config is a dict which maps interfaces to correct subnet in cidr notation
        interface_config = tn.read_until(prompt, timeout=1).decode().split('\r\n')[3:]
        interface_config = [list(filter(lambda s : s not in ['', 'up', 'down', 'default'], line.split(' '))) for line in interface_config]
        interface_config = [line for line in interface_config if len(line) > 1]
        interface_config = dict([(line[0], line[1]) for line in interface_config])

        # Check the configuration of all configs
        for interface in interface_config:
            cidr = interface_config[interface]
            try:
                if cidr == addressingplan[device][interface]:
                    if debug:
                        print(f"{device} {interface} already configured to {cidr}, skipping...")
                    skiplist.append(interface)
            except Exception as e:
                print(f"Whilst retrieving interface config for {device}: {e}")

        # Go to conf menu
        tn.write(b"conf\n")
        tn.read_until(conf_prompt)

        #
        # Per device config
        #

        # Configure OSPF
        private_subnet = addressingplan[device][PRIVATE_SUBNET]
        autonomous_system = addressingplan[device][AS]        
        if addressingplan[autonomous_system][DEVICE_COUNT] > 2:
            # Only configure ospf on larger AS
            tn.write(b'router ospf\n')
            tn.read_until(ospf_prompt,timeout=1)
            tn.write(f"network {private_subnet} area 0\n".encode())
            tn.read_until(ospf_prompt,timeout=1)
            tn.write(b"exit\n")
        # Configure interfaces
        for interface in addressingplan[device].keys():
            if interface in [COST, PUBLIC_SUBNET, PRIVATE_SUBNET, AS]:
                continue
            # Always configure OSPF because I'm too lazy to check if ospf is correct
            cost = addressingplan[device][COST][interface]
            if cost:
                tn.write(f"int {interface}\n".encode('ascii'))
                tn.read_until(if_conf_prompt, timeout=1).decode()
                tn.write(f"ip ospf cost {cost}\n".encode('ascii'))

            if interface not in skiplist:
                # Don't configure interfaces which already are correct
                if not cost:
                    tn.write(f"int {interface}\n".encode('ascii'))
                tn.read_until(if_conf_prompt, timeout=1).decode()
                if interface in interface_config.keys():
                    tn.write(f"no ip add {interface_config[interface]}\n".encode('ascii'))
                    (tn.read_until(if_conf_prompt, timeout=1).decode())
                tn.write(f"ip add {addressingplan[device][interface]}\n".encode('ascii'))
            if cost or interface not in skiplist:
                tn.read_until(if_conf_prompt, timeout=1).decode()
                tn.write(b"exit\n")


        # Leave conf menu and save changes
        tn.write(b"end\n")
        tn.read_until(prompt)
        tn.write(b"write\n")
        tn.read_until(prompt)
        
        tn.write(b"sh int bri\n")
        tn.read_until(prompt)


        return (0, device)

# Find the correct ip+mask to use for each interface according to the addressing plan.
# Parses a csv file based on the group's excel sheet.
with open(addressingfile, 'r') as f:
    device = ''
    for line in f.readlines():
        line = line.split(',')
        if line[0] in ignorewords: # Don't parse lines which don't contain interfaces
            if "As" in line[0]:
                autonomous_system = line[0]
                current_public_subnet = current_private_subnet = ''
                addressingplan[autonomous_system] = dict() 
                addressingplan[autonomous_system][DEVICE_COUNT] = 0
            if line[0] == "Private IP":
                current_private_subnet = f"{line[1]}/{line[3]}"
                addressingplan[autonomous_system][PRIVATE_SUBNET] = current_private_subnet
            if line[0] == "Public IP":
                current_public_subnet =  f"{line[1]}/{line[3]}"
                addressingplan[autonomous_system][PUBLIC_SUBNET] = current_public_subnet
            continue
        elif line[0]: # If there is a first eliment on a line, there is only an interface if 
                      # the line contains a new device.
            device = line[0]
            if device not in addressingplan:
                addressingplan[device] = dict()
                addressingplan[device][COST] = dict()
                addressingplan[device][PUBLIC_SUBNET] = current_public_subnet
                addressingplan[device][PRIVATE_SUBNET] = current_private_subnet
                addressingplan[device][AS] = autonomous_system
                addressingplan[autonomous_system][DEVICE_COUNT] += 1
            else:
                raise Exception(f"Device name {device} duplicated, all device names must be unique")

        # Current line describes interface for current device
        interface = line[1];    ip = line[2];   cidr_mask = line[3]; connected_device = line[4]; cost = line[5];

        if interface == 'loopback':
            interface = 'lo'

        addressingplan[device][interface] = f"{ip}/{cidr_mask}"
        addressingplan[device][COST][interface] = cost # Hacky but I'm not gonna change the dict structure now

# Print out full addressing information.
debug = True
if debug:
    pprint(addressingplan['R1'])


# Query the gns3 api for information about all devices.
node_hashes = gethash(addressingplan.keys())
nodes = [node for node in requests.get(rest_api_url).json() if node["node_id"] in node_hashes.values()]

if __name__ == '__main__':
    threadlist = []

    for node in [node for node in nodes if node['name'] == 'R3']:
        threadlist.append(threading.Thread(target=configure_node, args=(node, addressingplan)))
        threadlist[-1].start()
    
    for thread in threadlist:
        thread.join()
