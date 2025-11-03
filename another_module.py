from connected_variables import connected_variables as cv
import time

print('this is another module')
print(cv.a)

while True:
    time.sleep(1)
    cv.heart_beat()