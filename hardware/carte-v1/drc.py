#!/usr/bin/python3
import pcbnew, sys, re, collections
b = pcbnew.LoadBoard(sys.argv[1])
pcbnew.WriteDRCReport(b, "/tmp/drc.txt", pcbnew.EDA_UNITS_MILLIMETRES, True)
s = open("/tmp/drc.txt").read()
print(re.findall(r"\*\* Found \d+ [^\n]*", s))
kinds = collections.Counter(re.findall(r"\n\[(\w+)\]", s))
print(kinds)
