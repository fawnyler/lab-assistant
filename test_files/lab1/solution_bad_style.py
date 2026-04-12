"""Лабораторная №1: работает правильно, но плохой стиль кода."""
import sys,os,math
x=int(input())
if x<=0:print(0)
else:
 s=0
 for i in range(1,x+1):s+=i
 print(s)
