# pystrf
Python adaptation of cbassa's STRF satellite doppler analysis application: https://github.com/cbassa/strf

The purpose of this repository is to compile the originally C-developed CLI-based application into a user-friendly, GUI-based application that can be used for doppler curve analysis in the same way that the CLI version can, while improving upon its original functionality. 

Being built on Python, the application can be used on almost any operating system that Python3 or newer can be installed on. It is recommended that Python 3.12 or earlier be used, but no earlier than 3.9

Using the original application, I was annoyed with the fact that many of the libraries that are required as per the README are outdated, and the input file selection was fairly limited. This Python adaptation allows for the use of many different file types, as well as consolidates the generate FFTs and doppler curves into one window, allowing you to make observations with ease. 

It also being based in a GUI means that you can explore the charts a lot easier. 


## Installation
Simply pip -r requirements.txt in a venv and run main.py. Be sure to edit sites.txt to input your own coordinates and information, along with downloading whatever TLE set you need at space-track or celestrak.

## Future updates
The original C program allows for a live capture. It is a work in progress, I am not sure if it fully works yet... The offline inputs do work however. 
I will work on adapting anything else or adding anything else that is desired. 
