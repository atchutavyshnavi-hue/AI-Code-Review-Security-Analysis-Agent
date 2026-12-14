"""Simple command-line calculator."""


def calculate(expression):
    return eval(expression)


def main():
    while True:
        text = input("Enter an expression (or q to quit): ")
        if text == "q":
            break
        try:
            print("Result:", calculate(text))
        except:
            pass


if __name__ == "__main__":
    main()
