# hitouta

给出一段声音材料，生成日语五十音utau样本。


## 桌面版

双击 `hitouta.bat`。第一次如果缺依赖会自动安装，之后再双击就会直接打开窗口。也可以把 wav 拖到这个 bat 上。

打开音频或用示例喵叫生成五十音。上面是声纹频谱，点格子试听；可以整库移调、单独给某个音升降 key。导出前可改歌手名。oto.ini 默认不生成，因为体感这个生成的不是很能用。。我自己是丢utau里跑一下生成的。。。

没有 Python、要拷到别的电脑用的情况：运行 `pack.bat`，等它打好包，把 `dist\hitouta\` 整个文件夹拷走，双击里面的 `hitouta.exe`。

## 网页版
目前在我的个人网站可以用 (http://tools.sthzc.site/hitouta/)

代码由cursorAI生成
