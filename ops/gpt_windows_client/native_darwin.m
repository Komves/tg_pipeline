#import <AppKit/AppKit.h>
#include <stdlib.h>
#include <string.h>
#include "native_darwin.h"

extern void gpt_reopen_chrome(void);

static NSDictionary *credential_query(void) {
    return @{
        (id)kSecClass: (id)kSecClassGenericPassword,
        (id)kSecAttrService: @"com.vesya.gpt.proxy",
        (id)kSecAttrAccount: @"current-account"
    };
}

int32_t gpt_read_credential(void **data, size_t *size) {
    @autoreleasepool {
        NSMutableDictionary *query = [[credential_query() mutableCopy] autorelease];
        query[(id)kSecReturnData] = @YES;
        query[(id)kSecMatchLimit] = (id)kSecMatchLimitOne;
        CFTypeRef result = NULL;
        OSStatus status = SecItemCopyMatching((CFDictionaryRef)query, &result);
        if (status != errSecSuccess) return status;
        if (result == NULL || CFGetTypeID(result) != CFDataGetTypeID()) {
            if (result != NULL) CFRelease(result);
            return errSecDecode;
        }
        CFDataRef value = (CFDataRef)result;
        CFIndex length = CFDataGetLength(value);
        if (length <= 0 || length > 16384) {
            CFRelease(result);
            return errSecDecode;
        }
        void *copy = malloc((size_t)length);
        if (copy == NULL) {
            CFRelease(result);
            return errSecAllocate;
        }
        memcpy(copy, CFDataGetBytePtr(value), (size_t)length);
        CFRelease(result);
        *size = (size_t)length;
        *data = copy;
        return errSecSuccess;
    }
}

int32_t gpt_write_credential(const void *data, size_t size) {
    @autoreleasepool {
        NSData *value = [NSData dataWithBytes:data length:size];
        NSDictionary *query = credential_query();
        NSDictionary *attributes = @{(id)kSecValueData: value};
        OSStatus status = SecItemUpdate((CFDictionaryRef)query, (CFDictionaryRef)attributes);
        if (status != errSecItemNotFound) return status;
        NSMutableDictionary *item = [[query mutableCopy] autorelease];
        [item addEntriesFromDictionary:attributes];
        item[(id)kSecAttrLabel] = @"GPT · Веся";
        return SecItemAdd((CFDictionaryRef)item, NULL);
    }
}

void gpt_free_credential(void *data, size_t size) {
    if (data == NULL) return;
    volatile unsigned char *bytes = data;
    for (size_t i = 0; i < size; i++) bytes[i] = 0;
    free(data);
}

static void start_appkit(void) {
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
}

int gpt_prompt_credential(int retry, char **username, char **password) {
    @autoreleasepool {
        start_appkit();
        NSAlert *alert = [[[NSAlert alloc] init] autorelease];
        alert.messageText = @"GPT — подключение";
        alert.informativeText = retry
            ? @"Прокси отклонил сохранённые данные. Введи действующий логин и пароль от Веси."
            : @"Введи логин и пароль, которые прислала Веся. macOS сохранит их в Связке ключей.";
        [alert addButtonWithTitle:@"Подключить"];
        [alert addButtonWithTitle:@"Отмена"];

        NSView *fields = [[[NSView alloc] initWithFrame:NSMakeRect(0, 0, 300, 58)] autorelease];
        NSTextField *login = [[[NSTextField alloc] initWithFrame:NSMakeRect(0, 34, 300, 24)] autorelease];
        NSSecureTextField *secret = [[[NSSecureTextField alloc] initWithFrame:NSMakeRect(0, 2, 300, 24)] autorelease];
        login.placeholderString = @"Логин";
        secret.placeholderString = @"Пароль";
        [login setAccessibilityLabel:@"Логин"];
        [secret setAccessibilityLabel:@"Пароль"];
        login.nextKeyView = secret;
        [fields addSubview:login];
        [fields addSubview:secret];
        alert.accessoryView = fields;
        [alert.window setInitialFirstResponder:login];
        [NSApp activateIgnoringOtherApps:YES];
        if ([alert runModal] != NSAlertFirstButtonReturn) return 0;

        *username = strdup(login.stringValue.UTF8String);
        *password = strdup(secret.stringValue.UTF8String);
        if (*username == NULL || *password == NULL) {
            free(*username);
            if (*password != NULL) gpt_free_credential(*password, strlen(*password));
            return -1;
        }
        return 1;
    }
}

void gpt_notice(const char *message) {
    @autoreleasepool {
        start_appkit();
        NSAlert *alert = [[[NSAlert alloc] init] autorelease];
        alert.messageText = @"GPT";
        alert.informativeText = [NSString stringWithUTF8String:message] ?: @"Ошибка";
        [alert addButtonWithTitle:@"ОК"];
        [NSApp activateIgnoringOtherApps:YES];
        [alert runModal];
    }
}

@interface GPTAppDelegate : NSObject <NSApplicationDelegate>
- (void)openChrome:(id)sender;
@end

@implementation GPTAppDelegate
- (void)openChrome:(id)sender { gpt_reopen_chrome(); }
- (BOOL)applicationShouldHandleReopen:(NSApplication *)app hasVisibleWindows:(BOOL)visible {
    gpt_reopen_chrome();
    return NO;
}
@end

void gpt_run_app(void) {
    @autoreleasepool {
        start_appkit();
        GPTAppDelegate *delegate = [[[GPTAppDelegate alloc] init] autorelease];
        NSApp.delegate = delegate;
        NSMenu *bar = [[[NSMenu alloc] initWithTitle:@"Главное меню"] autorelease];
        NSMenuItem *appItem = [[[NSMenuItem alloc] init] autorelease];
        [bar addItem:appItem];
        NSMenu *appMenu = [[[NSMenu alloc] initWithTitle:@"GPT"] autorelease];
        [bar setSubmenu:appMenu forItem:appItem];
        NSMenuItem *open = [appMenu addItemWithTitle:@"Открыть ChatGPT и Telegram Web" action:@selector(openChrome:) keyEquivalent:@"o"];
        open.target = delegate;
        NSMenuItem *quit = [appMenu addItemWithTitle:@"Выйти из GPT" action:@selector(terminate:) keyEquivalent:@"q"];
        quit.target = NSApp;
        NSApp.mainMenu = bar;
        [NSApp run];
    }
}
