Output bat-png.gif
Set Shell "zsh"
Set FontSize 18
Set Width 640
Set Height 800
Set Theme {"background":"#16171C","foreground":"#FFF3E2","cursor":"#FFF3E2","selection":"#3A3B45","black":"#2A2B33","red":"#EE5A36","green":"#8CC07A","yellow":"#F6A21E","blue":"#7FA6D6","magenta":"#D08FB5","cyan":"#7DBFB8","white":"#FFF3E2","brightBlack":"#8F867C","brightRed":"#F47C5E","brightGreen":"#A6D496","brightYellow":"#FFC05C","brightBlue":"#A0C0E6","brightMagenta":"#E0ABC8","brightCyan":"#9AD4CD","brightWhite":"#FFFFFF"}
Set Padding 24
Set CursorBlink false
Hide
Type "bat --theme=ansi --style=numbers -P bakefile.py > /dev/null 2>&1"
Enter
Sleep 2s
Type "clear"
Enter
Sleep 1s
Show
Type "bat --theme=ansi --style=numbers -P bakefile.py"
Enter
Sleep 3s
