# Polytechnic College Assistant Frontend — Windows

This is the React + Vite frontend for the Polytechnic College Assistant. It includes a dashboard and UI sections for the AI assistant, college circulars, sports/events, notifications, fees, results, timetables and help-desk tickets.

## Requirements

1. Windows 10 or Windows 11.
2. Node.js LTS (includes npm): https://nodejs.org/
3. Internet access for the first dependency installation.

## Easiest way to run

1. Extract the ZIP to a normal folder, for example `C:\Projects\polytechnic-assistant-frontend`.
2. Install Node.js LTS from https://nodejs.org/ if it is not already installed.
3. Close and reopen File Explorer/Command Prompt after installing Node.js.
4. Double-click `run-windows.bat`.
5. Wait for Vite to show a local address, then open `http://localhost:5173` in Chrome or Edge.
6. To stop the server, click the terminal window and press `Ctrl+C`.

## Run using Command Prompt instead

Open Command Prompt in this folder and run:

```bat
node --version
npm --version
npm install
npm run dev
```

Then open `http://localhost:5173`.

## Build production files

Double-click `install-dependencies-windows.bat` once, then double-click `build-windows.bat`. The generated static website is written to `dist`. The `dist` folder can be hosted on a web server; it is not itself a Windows `.exe` installer.

## Important status

- This is a frontend project, not a Windows desktop executable.
- Demo notices, events, timetable entries and assistant replies are sample data.
- Ticket data may be stored locally in the browser for the demo.
- The real AI assistant is not connected to FastAPI, MongoDB, RAG or a production authentication service yet.
- Use official college information before publishing. Do not present demo dates, fees, results or circulars as real.
- Dependency installation and the production build must be run on your Windows computer; this package was not verified by installing npm dependencies in the build environment.
