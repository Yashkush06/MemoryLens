const { app, BrowserWindow } = require('electron');
app.whenReady().then(() => {
    const win = new BrowserWindow({ width: 800, height: 600 });
    win.loadURL('https://google.com');
    console.log('Window should be open now');
}).catch(err => {
    console.error('App start error:', err);
});
