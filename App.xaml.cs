using Microsoft.UI.Xaml;

namespace Pathguide;

public partial class App : Application
{
    private Window? _window;
    private SplashWindow? _splashWindow;

    public App()
    {
        UnhandledException += (_, args) =>
        {
            LogStartupError(args.Exception);
            args.Handled = true;
        };
        try { InitializeComponent(); }
        catch (Exception ex)
        {
            LogStartupError(ex);
            throw;
        }
    }

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        _ = LaunchWithSplashAsync();
    }

    private async Task LaunchWithSplashAsync()
    {
        try
        {
            _splashWindow = new SplashWindow();
            _splashWindow.Activate();
            await Task.Delay(1200);

            _window = new MainWindow();
            _window.Activate();
            await Task.Delay(150);
            _splashWindow.Close();
            _splashWindow = null;
        }
        catch (Exception ex)
        {
            LogStartupError(ex);
            _splashWindow?.Close();
            _splashWindow = null;
            throw;
        }
    }

    private static void LogStartupError(Exception exception)
    {
        try
        {
            File.AppendAllText(
                Path.Combine(AppContext.BaseDirectory, "pathguide-startup-error.log"),
                $"{DateTime.Now:O}\r\n{exception}\r\n\r\n");
        }
        catch { }
    }
}
